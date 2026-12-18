#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
obd2-dtc-decoder — فك أكواد أعطال OBD-II
Developer: Zeraig Amine
License: MIT

Python 3 standard library only. No network access.
أداة محلية لفك بنية كود العطل وعرض وصف الأكواد الشائعة المعروفة.
ملاحظة: الوصف العام لا يغني عن دليل صيانة السيارة المحددة؛
أكواد المصنّع (الرقم الثاني 1 غالباً) قد تختلف دلالتها بين الشركات.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

__version__ = "1.0.0"
DEVELOPER = "Zeraig Amine"

_CODE_RE = re.compile(r"^[PCBU][0-3][0-9A-F]{3}$")

SYSTEMS = {
    "P": ("Powertrain", "مجموعة نقل الحركة (المحرك وناقل الحركة)"),
    "C": ("Chassis", "الهيكل (الفرامل والتعليق والتوجيه)"),
    "B": ("Body", "جسم السيارة (الوسائد الهوائية والإضاءة وأنظمة الراحة)"),
    "U": ("Network", "شبكة الاتصال بين وحدات التحكم"),
}

# الرقم الثاني: التفسير الشائع، مع تنبيه أن 2/3 يختلفان حسب النظام والمصنّع.
CODE_TYPES = {
    "0": ("Generic (SAE)", "عام قياسي (SAE)"),
    "1": ("Manufacturer specific", "خاص بالمصنّع غالباً"),
    "2": ("Generic or manufacturer specific (depends on system/make)",
          "عام أو خاص بالمصنّع حسب النظام والشركة — راجع دليل السيارة"),
    "3": ("Generic or manufacturer specific (depends on system/make)",
          "عام أو خاص بالمصنّع حسب النظام والشركة — راجع دليل السيارة"),
}

# الفئة الفرعية حسب الحرف الثالث لأكواد P (التقسيم القياسي المعروف).
P_SUBSYSTEMS = {
    "0": ("Fuel and air metering / auxiliary emission controls",
          "قياس الوقود والهواء / أنظمة انبعاثات مساعدة"),
    "1": ("Fuel and air metering", "قياس الوقود والهواء"),
    "2": ("Fuel and air metering (injector circuit)",
          "قياس الوقود والهواء (دائرة البخاخات)"),
    "3": ("Ignition system / misfire", "نظام الإشعال / الاحتراق الخاطئ (Misfire)"),
    "4": ("Auxiliary emission controls", "أنظمة التحكم بالانبعاثات المساعدة"),
    "5": ("Vehicle speed, idle control and auxiliary inputs",
          "سرعة السيارة والتحكم بالتباطؤ (Idle) ومداخل مساعدة"),
    "6": ("Computer output circuit", "دائرة مخرجات وحدة التحكم (ECU/PCM)"),
    "7": ("Transmission", "ناقل الحركة"),
    "8": ("Transmission", "ناقل الحركة"),
    "9": ("Transmission / hybrid related", "ناقل الحركة / أنظمة مرتبطة بالهجين"),
    "A": ("Hybrid propulsion", "الدفع الهجين"),
    "B": ("Hybrid battery system", "نظام بطارية الهجين"),
    "C": ("Hybrid system", "نظام الهجين"),
}

SEVERITIES = {
    "low": "منخفضة",
    "medium": "متوسطة",
    "high": "عالية",
    "critical": "حرجة — تجنب القيادة حتى الفحص",
}


def _entry(en, ar, severity, causes_ar, causes_en, steps_ar, steps_en):
    return {
        "description_en": en,
        "description_ar": ar,
        "severity": severity,
        "possible_causes_ar": causes_ar,
        "possible_causes_en": causes_en,
        "first_checks_ar": steps_ar,
        "first_checks_en": steps_en,
    }


# قاعدة أكواد شائعة بالمعاني القياسية المعروفة (SAE J2012 للأكواد العامة).
# الخطورة تقديرية عامة وتتغير حسب أعراض السيارة الفعلية.
KNOWN_CODES = {
    "P0011": _entry(
        "Camshaft Position 'A' Timing Over-Advanced or System Performance (Bank 1)",
        "توقيت عمود الكامات A متقدم أكثر من اللازم أو أداء النظام (الصف 1)", "high",
        ["انخفاض مستوى/ضغط زيت المحرك أو زيت متسخ", "صمام التحكم بتوقيت الكامات (OCV/VVT) عالق", "مشكلة في سلسلة/حزام التوقيت"],
        ["Low/dirty engine oil or low oil pressure", "Stuck VVT/OCV solenoid", "Timing chain/belt problem"],
        ["افحص مستوى الزيت وحالته أولاً", "امسح الكود وراقب عودته مع بيانات حية لزاوية الكامات", "اختبر صمام VVT كهربائياً وميكانيكياً حسب الدليل"],
        ["Check oil level and condition first", "Clear and monitor with live cam-angle data", "Test the VVT solenoid per service manual"]),
    "P0101": _entry(
        "Mass or Volume Air Flow Circuit Range/Performance",
        "دائرة حساس تدفق الهواء (MAF) خارج النطاق/الأداء", "medium",
        ["حساس MAF متسخ أو تالف", "تسرب هواء بعد الحساس", "فلتر هواء مسدود"],
        ["Dirty or faulty MAF sensor", "Air leak after the sensor", "Clogged air filter"],
        ["افحص فلتر الهواء وخراطيم السحب من التسرب", "نظّف حساس MAF بمنظف مخصص فقط", "قارن قراءة MAF الحية بالقيم المتوقعة"],
        ["Inspect air filter and intake hoses for leaks", "Clean MAF with dedicated cleaner only", "Compare live MAF reading with expected values"]),
    "P0113": _entry(
        "Intake Air Temperature Sensor 1 Circuit High",
        "دائرة حساس حرارة هواء السحب 1 مرتفعة", "medium",
        ["فيشة الحساس مفصولة أو مؤكسدة", "قطع في الأسلاك", "حساس تالف"],
        ["Disconnected/corroded connector", "Open wiring", "Faulty sensor"],
        ["افحص الفيشة والأسلاك بصرياً", "قِس مقاومة الحساس وقارنها بجدول الحرارة", "تحقق من جهد الإشارة عند وحدة التحكم"],
        ["Inspect connector and wiring", "Measure sensor resistance vs temperature table", "Check signal voltage at the ECU"]),
    "P0128": _entry(
        "Coolant Thermostat (Coolant Temperature Below Thermostat Regulating Temperature)",
        "ثرموستات التبريد: حرارة سائل التبريد أقل من حرارة التنظيم", "medium",
        ["ثرموستات عالق مفتوحاً", "مستوى سائل تبريد منخفض", "حساس حرارة يعطي قراءة خاطئة"],
        ["Thermostat stuck open", "Low coolant level", "Faulty coolant temperature sensor"],
        ["راقب حرارة المحرك الحية أثناء التسخين", "افحص مستوى سائل التبريد", "اختبر الثرموستات أو استبدله مع الحشية"],
        ["Watch live coolant temperature during warm-up", "Check coolant level", "Test or replace thermostat with gasket"]),
    "P0135": _entry(
        "O2 Sensor Heater Circuit (Bank 1, Sensor 1)",
        "دائرة سخان حساس الأكسجين (الصف 1، الحساس 1)", "medium",
        ["سخان الحساس محترق", "فيوز أو أسلاك تالفة", "فيشة مؤكسدة"],
        ["Burned sensor heater element", "Blown fuse or damaged wiring", "Corroded connector"],
        ["قِس مقاومة عنصر السخان", "افحص الفيوز وجهد التغذية والأرضي", "استبدل الحساس إن كان السخان مفتوحاً"],
        ["Measure heater element resistance", "Check fuse, power and ground", "Replace sensor if heater is open"]),
    "P0141": _entry(
        "O2 Sensor Heater Circuit (Bank 1, Sensor 2)",
        "دائرة سخان حساس الأكسجين (الصف 1، الحساس 2)", "low",
        ["سخان الحساس محترق", "أسلاك/فيشة تالفة", "فيوز محترق"],
        ["Burned heater element", "Damaged wiring/connector", "Blown fuse"],
        ["قِس مقاومة السخان", "افحص التغذية والأرضي والفيوز", "استبدل الحساس عند الحاجة"],
        ["Measure heater resistance", "Check power, ground and fuse", "Replace sensor if needed"]),
    "P0171": _entry(
        "System Too Lean (Bank 1)",
        "الخليط فقير أكثر من اللازم (الصف 1)", "high",
        ["تسرب هواء/فراغ (Vacuum leak)", "حساس MAF متسخ", "ضغط وقود منخفض أو بخاخات مسدودة"],
        ["Vacuum/air leak", "Dirty MAF sensor", "Low fuel pressure or clogged injectors"],
        ["افحص خراطيم الفراغ والسحب", "راجع تصحيحات الوقود (Fuel Trim) الحية", "قِس ضغط الوقود ونظّف MAF"],
        ["Inspect vacuum and intake hoses", "Review live fuel trims", "Measure fuel pressure and clean MAF"]),
    "P0172": _entry(
        "System Too Rich (Bank 1)",
        "الخليط غني أكثر من اللازم (الصف 1)", "high",
        ["بخاخ يسرب أو عالق مفتوحاً", "منظم ضغط وقود تالف", "حساس MAF/حرارة يعطي قراءة خاطئة"],
        ["Leaking/stuck injector", "Faulty fuel pressure regulator", "Incorrect MAF/temperature reading"],
        ["راجع تصحيحات الوقود الحية", "قِس ضغط الوقود وثباته بعد الإطفاء", "افحص البخاخات وحساس MAF"],
        ["Review live fuel trims", "Measure fuel pressure and hold pressure", "Check injectors and MAF"]),
    "P0201": _entry(
        "Injector Circuit / Open — Cylinder 1",
        "دائرة بخاخ الأسطوانة 1 مفتوحة/معطلة", "high",
        ["فيشة بخاخ مفصولة/مؤكسدة", "قطع أسلاك", "بخاخ تالف كهربائياً"],
        ["Disconnected/corroded injector connector", "Open wiring", "Electrically faulty injector"],
        ["افحص الفيشة والأسلاك", "قِس مقاومة البخاخ وقارنها ببقية الأسطوانات", "تحقق من نبضة التحكم بمصباح اختبار مناسب"],
        ["Inspect connector and wiring", "Measure injector resistance vs other cylinders", "Check control pulse with a suitable test light"]),
    "P0300": _entry(
        "Random / Multiple Cylinder Misfire Detected",
        "احتراق خاطئ عشوائي/في أسطوانات متعددة", "critical",
        ["شمعات/ملفات إشعال ضعيفة", "تسرب هواء أو ضغط وقود منخفض", "انخفاض ضغط الأسطوانات (Compression)"],
        ["Weak spark plugs/coils", "Air leak or low fuel pressure", "Low cylinder compression"],
        ["تجنب القيادة الطويلة لحماية المحفز", "افحص الشمعات والملفات", "راجع بيانات الاحتراق الخاطئ لكل أسطوانة وتصحيحات الوقود"],
        ["Avoid prolonged driving to protect the catalyst", "Inspect plugs and coils", "Review per-cylinder misfire counters and fuel trims"]),
    "P0301": _entry(
        "Cylinder 1 Misfire Detected", "احتراق خاطئ في الأسطوانة 1", "high",
        ["شمعة أو ملف إشعال الأسطوانة 1", "بخاخ الأسطوانة 1", "ضغط أسطوانة منخفض"],
        ["Cylinder 1 plug/coil", "Cylinder 1 injector", "Low cylinder compression"],
        ["بدّل ملف/شمعة الأسطوانة 1 مع أسطوانة أخرى وراقب انتقال الكود", "افحص البخاخ وفيشته", "قِس ضغط الأسطوانة عند استمرار العطل"],
        ["Swap coil/plug with another cylinder and see if code moves", "Check injector and connector", "Measure compression if fault remains"]),
    "P0302": _entry(
        "Cylinder 2 Misfire Detected", "احتراق خاطئ في الأسطوانة 2", "high",
        ["شمعة أو ملف إشعال الأسطوانة 2", "بخاخ الأسطوانة 2", "ضغط أسطوانة منخفض"],
        ["Cylinder 2 plug/coil", "Cylinder 2 injector", "Low cylinder compression"],
        ["بدّل الملف/الشمعة مع أسطوانة أخرى وراقب انتقال الكود", "افحص البخاخ وفيشته", "قِس ضغط الأسطوانة عند استمرار العطل"],
        ["Swap coil/plug and see if code moves", "Check injector and connector", "Measure compression if fault remains"]),
    "P0303": _entry(
        "Cylinder 3 Misfire Detected", "احتراق خاطئ في الأسطوانة 3", "high",
        ["شمعة أو ملف إشعال الأسطوانة 3", "بخاخ الأسطوانة 3", "ضغط أسطوانة منخفض"],
        ["Cylinder 3 plug/coil", "Cylinder 3 injector", "Low cylinder compression"],
        ["بدّل الملف/الشمعة مع أسطوانة أخرى وراقب انتقال الكود", "افحص البخاخ وفيشته", "قِس ضغط الأسطوانة عند استمرار العطل"],
        ["Swap coil/plug and see if code moves", "Check injector and connector", "Measure compression if fault remains"]),
    "P0304": _entry(
        "Cylinder 4 Misfire Detected", "احتراق خاطئ في الأسطوانة 4", "high",
        ["شمعة أو ملف إشعال الأسطوانة 4", "بخاخ الأسطوانة 4", "ضغط أسطوانة منخفض"],
        ["Cylinder 4 plug/coil", "Cylinder 4 injector", "Low cylinder compression"],
        ["بدّل الملف/الشمعة مع أسطوانة أخرى وراقب انتقال الكود", "افحص البخاخ وفيشته", "قِس ضغط الأسطوانة عند استمرار العطل"],
        ["Swap coil/plug and see if code moves", "Check injector and connector", "Measure compression if fault remains"]),
    "P0325": _entry(
        "Knock Sensor 1 Circuit (Bank 1 or Single Sensor)",
        "دائرة حساس الطرق/الاهتزاز 1 (الصف 1 أو حساس وحيد)", "medium",
        ["حساس طرق تالف", "أسلاك/فيشة تالفة", "ربط الحساس بعزم غير صحيح"],
        ["Faulty knock sensor", "Damaged wiring/connector", "Incorrect sensor torque"],
        ["افحص الفيشة والأسلاك", "تحقق من عزم ربط الحساس حسب الدليل", "استبدل الحساس إن استمر الكود"],
        ["Inspect connector and wiring", "Verify sensor torque per manual", "Replace sensor if code persists"]),
    "P0335": _entry(
        "Crankshaft Position Sensor 'A' Circuit",
        "دائرة حساس موضع عمود المرفق A", "critical",
        ["حساس عمود مرفق تالف", "أسلاك/فيشة تالفة", "ترس الإشارة متسخ أو تالف"],
        ["Faulty crankshaft sensor", "Damaged wiring/connector", "Dirty/damaged reluctor ring"],
        ["افحص الفيشة والأسلاك", "راقب إشارة RPM أثناء التدوير", "اختبر الحساس ومسافته عن ترس الإشارة"],
        ["Inspect connector and wiring", "Watch RPM signal while cranking", "Test sensor and air gap"]),
    "P0340": _entry(
        "Camshaft Position Sensor 'A' Circuit (Bank 1 or Single Sensor)",
        "دائرة حساس موضع عمود الكامات A (الصف 1 أو حساس وحيد)", "high",
        ["حساس كامات تالف", "أسلاك/فيشة تالفة", "مشكلة توقيت ميكانيكية"],
        ["Faulty camshaft sensor", "Damaged wiring/connector", "Mechanical timing problem"],
        ["افحص الفيشة والتغذية والأرضي", "راقب إشارة الحساس ببيانات حية/أوسيلوسكوب", "تحقق من علامات التوقيت عند الحاجة"],
        ["Check connector, power and ground", "Observe signal with live data/oscilloscope", "Verify timing marks if needed"]),
    "P0401": _entry(
        "Exhaust Gas Recirculation Flow Insufficient Detected",
        "تدفق إعادة تدوير غاز العادم (EGR) غير كافٍ", "medium",
        ["صمام EGR عالق مغلقاً بالكربون", "قنوات EGR مسدودة", "مشكلة تحكم/فراغ بالصمام"],
        ["EGR valve stuck closed with carbon", "Blocked EGR passages", "Valve control/vacuum problem"],
        ["افحص صمام EGR وحركته", "نظّف القنوات المسدودة بالكربون", "اختبر أمر الفتح مقابل الاستجابة بالبيانات الحية"],
        ["Inspect EGR valve movement", "Clean carbon-blocked passages", "Compare commanded vs actual EGR in live data"]),
    "P0420": _entry(
        "Catalyst System Efficiency Below Threshold (Bank 1)",
        "كفاءة المحفز (الكتلايزر) أقل من الحد (الصف 1)", "medium",
        ["محفز متدهور", "حساس أكسجين خلفي تالف", "تسرب عادم قبل الحساسات أو احتراق خاطئ سابق"],
        ["Degraded catalyst", "Faulty downstream O2 sensor", "Exhaust leak or prior misfire"],
        ["أصلح أي احتراق خاطئ/تسرب عادم أولاً", "قارن إشارتي حساس الأكسجين الأمامي والخلفي", "قيّم المحفز بعد التأكد من الحساسات"],
        ["Fix any misfire/exhaust leak first", "Compare upstream vs downstream O2 signals", "Evaluate catalyst after sensors are verified"]),
    "P0430": _entry(
        "Catalyst System Efficiency Below Threshold (Bank 2)",
        "كفاءة المحفز أقل من الحد (الصف 2)", "medium",
        ["محفز متدهور", "حساس أكسجين خلفي تالف", "تسرب عادم أو احتراق خاطئ سابق"],
        ["Degraded catalyst", "Faulty downstream O2 sensor", "Exhaust leak or prior misfire"],
        ["أصلح الاحتراق الخاطئ/تسرب العادم أولاً", "قارن إشارتي الحساس الأمامي والخلفي للصف 2", "قيّم المحفز بعد التأكد من الحساسات"],
        ["Fix misfire/exhaust leak first", "Compare Bank 2 upstream vs downstream O2", "Evaluate catalyst after sensors are verified"]),
    "P0440": _entry(
        "Evaporative Emission Control System Malfunction",
        "خلل في نظام التحكم بانبعاثات التبخر (EVAP)", "low",
        ["غطاء وقود غير محكم", "خرطوم EVAP تالف", "صمام تطهير/تنفيس عالق"],
        ["Loose fuel cap", "Damaged EVAP hose", "Stuck purge/vent valve"],
        ["أحكم غطاء الوقود وامسح الكود وراقب", "افحص الخراطيم بصرياً", "اختبر صمامات التطهير والتنفيس"],
        ["Tighten fuel cap, clear and monitor", "Visually inspect hoses", "Test purge and vent valves"]),
    "P0442": _entry(
        "Evaporative Emission System Leak Detected (Small Leak)",
        "تسرب صغير في نظام انبعاثات التبخر (EVAP)", "low",
        ["غطاء وقود تالف/غير محكم", "خرطوم أو وصلة متشققة", "صمام تنفيس لا يغلق تماماً"],
        ["Damaged/loose fuel cap", "Cracked hose or fitting", "Vent valve not sealing"],
        ["افحص غطاء الوقود وحشيته", "افحص الخراطيم والوصلات", "اختبار دخان (Smoke test) لتحديد التسرب"],
        ["Check fuel cap and seal", "Inspect hoses and fittings", "Smoke test to locate the leak"]),
    "P0446": _entry(
        "Evaporative Emission System Vent Control Circuit",
        "دائرة التحكم بصمام تنفيس نظام EVAP", "low",
        ["صمام تنفيس تالف كهربائياً", "أسلاك/فيشة تالفة", "انسداد فلتر/خرطوم التنفيس"],
        ["Electrically faulty vent valve", "Damaged wiring/connector", "Blocked vent filter/hose"],
        ["افحص الفيشة والأسلاك قرب علبة الفحم", "قِس مقاومة الصمام", "تحقق من عدم انسداد مسار التنفيس"],
        ["Inspect connector/wiring near canister", "Measure valve resistance", "Check vent path for blockage"]),
    "P0455": _entry(
        "Evaporative Emission System Leak Detected (Large Leak)",
        "تسرب كبير في نظام انبعاثات التبخر (EVAP)", "low",
        ["غطاء وقود مفقود/مفتوح", "خرطوم EVAP مفصول أو مقطوع", "علبة فحم متشققة"],
        ["Missing/open fuel cap", "Disconnected or cut EVAP hose", "Cracked charcoal canister"],
        ["افحص غطاء الوقود أولاً", "تتبع خراطيم EVAP من الخزان إلى المحرك", "اختبار دخان عند عدم ظهور التسرب"],
        ["Check fuel cap first", "Trace EVAP hoses from tank to engine", "Smoke test if leak is not visible"]),
    "P0500": _entry(
        "Vehicle Speed Sensor 'A'", "حساس سرعة السيارة A", "medium",
        ["حساس سرعة تالف", "أسلاك/فيشة تالفة", "ترس إشارة تالف"],
        ["Faulty speed sensor", "Damaged wiring/connector", "Damaged reluctor"],
        ["قارن سرعة السيارة بالبيانات الحية مع عداد السرعة", "افحص الفيشة والأسلاك", "اختبر إشارة الحساس أثناء دوران العجلات بأمان"],
        ["Compare live vehicle speed with speedometer", "Inspect connector and wiring", "Test sensor signal while wheels turn safely"]),
    "P0507": _entry(
        "Idle Air Control System RPM Higher Than Expected",
        "دورات التباطؤ (Idle) أعلى من المتوقع", "medium",
        ["تسرب هواء/فراغ", "بوابة خانق متسخة أو عالقة", "صمام تحكم بالتباطؤ عالق"],
        ["Vacuum/air leak", "Dirty/sticking throttle body", "Stuck idle air control valve"],
        ["افحص تسربات الفراغ", "نظّف بوابة الخانق وأعد تعليم التباطؤ حسب الدليل", "راجع دورات المحرك الحية مقابل الهدف"],
        ["Check for vacuum leaks", "Clean throttle body and relearn idle per manual", "Compare live RPM with target"]),
    "P0606": _entry(
        "ECM/PCM Processor", "معالج وحدة تحكم المحرك/ناقل الحركة (ECM/PCM)", "critical",
        ["جهد تغذية/أرضي ضعيف للوحدة", "برمجة وحدة غير مكتملة", "عطل داخلي بالوحدة"],
        ["Poor ECU power/ground", "Incomplete ECU programming", "Internal ECU fault"],
        ["افحص جهد البطارية وتغذيات وأراضي الوحدة", "تحقق من تحديثات البرمجة لدى الوكيل/المختص", "لا تستبدل الوحدة قبل استبعاد التغذية والأسلاك"],
        ["Check battery voltage and ECU powers/grounds", "Check for software updates with dealer/specialist", "Do not replace ECU before ruling out power/wiring"]),
    "P0700": _entry(
        "Transmission Control System (MIL Request)",
        "نظام التحكم بناقل الحركة (طلب إضاءة لمبة الأعطال)", "high",
        ["كود مرافق مخزن في وحدة ناقل الحركة TCM", "مشكلة كهربائية/هيدروليكية بناقل الحركة"],
        ["Companion code stored in the TCM", "Transmission electrical/hydraulic problem"],
        ["اقرأ أكواد وحدة ناقل الحركة TCM مباشرة", "افحص مستوى وحالة زيت ناقل الحركة حسب الإجراء", "لا تعتمد على P0700 وحده للتشخيص"],
        ["Read TCM codes directly", "Check transmission fluid level/condition per procedure", "Do not diagnose from P0700 alone"]),
    "P0715": _entry(
        "Input/Turbine Speed Sensor 'A' Circuit",
        "دائرة حساس سرعة الدخل/التوربين A في ناقل الحركة", "high",
        ["حساس سرعة دخل تالف", "أسلاك/فيشة تالفة", "زيت ناقل حركة متدهور/ملوث بمعدن"],
        ["Faulty input speed sensor", "Damaged wiring/connector", "Degraded/metal-contaminated fluid"],
        ["راقب سرعتي الدخل والخرج بالبيانات الحية", "افحص الفيشة والأسلاك", "افحص حالة زيت ناقل الحركة"],
        ["Watch input/output speeds in live data", "Inspect connector and wiring", "Check transmission fluid condition"]),
    "P0730": _entry(
        "Incorrect Gear Ratio", "نسبة ترس غير صحيحة في ناقل الحركة", "high",
        ["انزلاق قابض داخلي", "مستوى/ضغط زيت ناقل حركة غير صحيح", "حساس سرعة يعطي قراءة خاطئة"],
        ["Internal clutch slip", "Incorrect fluid level/pressure", "Incorrect speed sensor reading"],
        ["افحص مستوى وحالة الزيت بالإجراء الصحيح", "راقب الغيارات وسرعات الدخل/الخرج حية", "تجنب القيادة القاسية حتى التشخيص"],
        ["Check fluid level/condition with correct procedure", "Monitor gears and input/output speeds live", "Avoid harsh driving until diagnosed"]),
    "P0741": _entry(
        "Torque Converter Clutch Circuit Performance / Stuck Off",
        "أداء دائرة قابض محول العزم / عالق غير مشغّل", "medium",
        ["صمام ملف قابض محول العزم (TCC solenoid)", "قابض محول عزم متآكل", "زيت/ضغط هيدروليكي غير صحيح"],
        ["TCC solenoid fault", "Worn torque converter clutch", "Incorrect fluid/hydraulic pressure"],
        ["راقب أمر TCC وانزلاقه بالبيانات الحية", "افحص الزيت ومستواه", "اختبر صمام TCC كهربائياً"],
        ["Monitor TCC command and slip in live data", "Check fluid and level", "Electrically test TCC solenoid"]),
    "P2135": _entry(
        "Throttle/Pedal Position Sensor/Switch 'A'/'B' Voltage Correlation",
        "عدم تطابق جهد حساسي موضع الخانق/الدواسة A وB", "high",
        ["حساس موضع خانق/دواسة تالف", "أسلاك/فيشة تالفة", "بوابة خانق متسخة/عالقة"],
        ["Faulty throttle/pedal position sensor", "Damaged wiring/connector", "Dirty/sticking throttle body"],
        ["قارن قراءتي A وB أثناء تحريك الدواسة ببطء", "افحص الفيشات والأسلاك", "أعد تعليم بوابة الخانق حسب الدليل بعد الإصلاح"],
        ["Compare A/B readings while slowly moving pedal", "Inspect connectors and wiring", "Relearn throttle body per manual after repair"]),
    "C0035": _entry(
        "Left Front Wheel Speed Sensor Circuit",
        "دائرة حساس سرعة العجلة الأمامية اليسرى", "high",
        ["حساس سرعة عجلة تالف", "أسلاك مقطوعة/مؤكسدة قرب العجلة", "حلقة إشارة متسخة/تالفة"],
        ["Faulty wheel speed sensor", "Broken/corroded wiring near wheel", "Dirty/damaged tone ring"],
        ["راقب سرعات العجلات الأربع حية أثناء قيادة بطيئة آمنة", "افحص سلك الحساس مع حركة التوجيه", "نظّف/افحص حلقة الإشارة"],
        ["Watch all four wheel speeds live at low safe speed", "Inspect sensor wiring through steering movement", "Clean/inspect tone ring"]),
    "C0040": _entry(
        "Right Front Wheel Speed Sensor Circuit",
        "دائرة حساس سرعة العجلة الأمامية اليمنى", "high",
        ["حساس سرعة عجلة تالف", "أسلاك مقطوعة/مؤكسدة", "حلقة إشارة متسخة/تالفة"],
        ["Faulty wheel speed sensor", "Broken/corroded wiring", "Dirty/damaged tone ring"],
        ["راقب سرعات العجلات الأربع حية", "افحص سلك الحساس والفيشة", "نظّف/افحص حلقة الإشارة"],
        ["Watch all four wheel speeds live", "Inspect sensor wiring and connector", "Clean/inspect tone ring"]),
    "C0045": _entry(
        "Left Rear Wheel Speed Sensor Circuit",
        "دائرة حساس سرعة العجلة الخلفية اليسرى", "high",
        ["حساس سرعة عجلة تالف", "أسلاك مقطوعة/مؤكسدة", "حلقة إشارة متسخة/تالفة"],
        ["Faulty wheel speed sensor", "Broken/corroded wiring", "Dirty/damaged tone ring"],
        ["راقب سرعات العجلات الأربع حية", "افحص سلك الحساس والفيشة", "نظّف/افحص حلقة الإشارة"],
        ["Watch all four wheel speeds live", "Inspect sensor wiring and connector", "Clean/inspect tone ring"]),
    "C0050": _entry(
        "Right Rear Wheel Speed Sensor Circuit",
        "دائرة حساس سرعة العجلة الخلفية اليمنى", "high",
        ["حساس سرعة عجلة تالف", "أسلاك مقطوعة/مؤكسدة", "حلقة إشارة متسخة/تالفة"],
        ["Faulty wheel speed sensor", "Broken/corroded wiring", "Dirty/damaged tone ring"],
        ["راقب سرعات العجلات الأربع حية", "افحص سلك الحساس والفيشة", "نظّف/افحص حلقة الإشارة"],
        ["Watch all four wheel speeds live", "Inspect sensor wiring and connector", "Clean/inspect tone ring"]),
    "U0073": _entry(
        "Control Module Communication Bus 'A' Off",
        "انقطاع ناقل اتصال وحدات التحكم A (CAN Bus Off)", "critical",
        ["قصر/قطع في أسلاك CAN", "وحدة تحكم تسحب الناقل للأسفل", "جهد بطارية/أرضي ضعيف"],
        ["Short/open in CAN wiring", "A module pulling the bus down", "Weak battery voltage/ground"],
        ["افحص جهد البطارية والأراضي أولاً", "قِس مقاومة CAN-H/CAN-L مع فصل البطارية حسب الدليل", "افصل الوحدات تباعاً لعزل الوحدة المسببة"],
        ["Check battery voltage and grounds first", "Measure CAN-H/CAN-L resistance per manual", "Disconnect modules one by one to isolate the culprit"]),
    "U0100": _entry(
        "Lost Communication With ECM/PCM 'A'",
        "فقدان الاتصال مع وحدة تحكم المحرك ECM/PCM A", "critical",
        ["تغذية/أرضي وحدة المحرك مقطوع", "فيوز محترق", "خلل أسلاك CAN أو الوحدة نفسها"],
        ["Lost ECU power/ground", "Blown fuse", "CAN wiring or ECU fault"],
        ["افحص فيوزات وتغذيات وأراضي وحدة المحرك", "تحقق إن كانت الوحدة تستجيب لجهاز الفحص", "افحص أسلاك CAN قبل استبدال الوحدة"],
        ["Check ECU fuses, powers and grounds", "Check whether ECU responds to scan tool", "Inspect CAN wiring before replacing ECU"]),
    "U0101": _entry(
        "Lost Communication With Transmission Control Module (TCM)",
        "فقدان الاتصال مع وحدة تحكم ناقل الحركة TCM", "high",
        ["تغذية/أرضي TCM مقطوع", "فيوز محترق", "خلل CAN أو وحدة TCM"],
        ["Lost TCM power/ground", "Blown fuse", "CAN or TCM fault"],
        ["افحص فيوزات وتغذيات TCM", "تحقق من استجابة TCM لجهاز الفحص", "افحص أسلاك CAN والفيشات"],
        ["Check TCM fuses and powers", "Check TCM response to scan tool", "Inspect CAN wiring and connectors"]),
    "U0121": _entry(
        "Lost Communication With Anti-Lock Brake System (ABS) Control Module",
        "فقدان الاتصال مع وحدة تحكم الفرامل المانعة للانغلاق ABS", "high",
        ["تغذية/أرضي وحدة ABS مقطوع", "فيوز محترق", "خلل CAN أو وحدة ABS"],
        ["Lost ABS power/ground", "Blown fuse", "CAN or ABS module fault"],
        ["افحص فيوزات وتغذيات وأراضي ABS", "تحقق من استجابة الوحدة لجهاز الفحص", "افحص فيشة الوحدة من الماء/الأكسدة"],
        ["Check ABS fuses, powers and grounds", "Check module response to scan tool", "Inspect module connector for water/corrosion"]),
    "U0155": _entry(
        "Lost Communication With Instrument Panel Cluster (IPC) Control Module",
        "فقدان الاتصال مع وحدة لوحة العدادات IPC", "medium",
        ["تغذية/أرضي لوحة العدادات مقطوع", "فيوز محترق", "خلل CAN أو اللوحة نفسها"],
        ["Lost cluster power/ground", "Blown fuse", "CAN or cluster fault"],
        ["افحص فيوزات وتغذيات اللوحة", "تحقق من عمل العدادات واللمبات", "افحص أسلاك CAN والفيشات"],
        ["Check cluster fuses and powers", "Verify gauges and warning lamps operation", "Inspect CAN wiring and connectors"]),
}


@dataclass
class DecodedCode:
    code: str
    valid: bool
    error: str = ""
    system_en: str = ""
    system_ar: str = ""
    code_type_en: str = ""
    code_type_ar: str = ""
    subsystem_en: str = ""
    subsystem_ar: str = ""
    known: bool = False
    description_en: str = ""
    description_ar: str = ""
    severity: str = ""
    severity_ar: str = ""
    possible_causes_ar: list = field(default_factory=list)
    possible_causes_en: list = field(default_factory=list)
    first_checks_ar: list = field(default_factory=list)
    first_checks_en: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_code(raw: str) -> str:
    """إزالة المسافات والشرطات وتحويل الحروف لكبيرة."""
    if not isinstance(raw, str):
        raise TypeError("code must be a string")
    return re.sub(r"[\s\-_]", "", raw).upper()


def decode_code(raw: str) -> DecodedCode:
    """فك كود واحد. يعيد نتيجة valid=False مع رسالة خطأ واضحة عند الخلل."""
    try:
        code = normalize_code(raw)
    except TypeError as exc:
        return DecodedCode(code=str(raw), valid=False, error=str(exc))
    if not code:
        return DecodedCode(code=code, valid=False, error="الكود فارغ / Empty code")
    if len(code) != 5:
        return DecodedCode(
            code=code, valid=False,
            error=f"طول الكود يجب أن يكون 5 خانات (مثال P0300)، المدخل: {code!r} "
                  f"/ Code must be 5 characters (e.g. P0300)")
    if not _CODE_RE.match(code):
        return DecodedCode(
            code=code, valid=False,
            error="بنية غير صالحة: حرف P/C/B/U ثم رقم 0-3 ثم 3 خانات سداسية عشرية "
                  "(مثال P0300) / Invalid structure: P/C/B/U + digit 0-3 + 3 hex digits")
    system_en, system_ar = SYSTEMS[code[0]]
    type_en, type_ar = CODE_TYPES[code[1]]
    if code[0] == "P" and code[2] in P_SUBSYSTEMS:
        sub_en, sub_ar = P_SUBSYSTEMS[code[2]]
    elif code[0] == "P":
        sub_en, sub_ar = "Powertrain subsystem (see service manual)", \
            "نظام فرعي لنقل الحركة (راجع دليل الصيانة)"
    else:
        sub_en, sub_ar = f"{system_en} subsystem (see service manual)", \
            f"نظام فرعي ضمن {system_ar} (راجع دليل الصيانة)"
    result = DecodedCode(
        code=code, valid=True, system_en=system_en, system_ar=system_ar,
        code_type_en=type_en, code_type_ar=type_ar,
        subsystem_en=sub_en, subsystem_ar=sub_ar)
    known = KNOWN_CODES.get(code)
    if known:
        result.known = True
        result.description_en = known["description_en"]
        result.description_ar = known["description_ar"]
        result.severity = known["severity"]
        result.severity_ar = SEVERITIES[known["severity"]]
        result.possible_causes_ar = list(known["possible_causes_ar"])
        result.possible_causes_en = list(known["possible_causes_en"])
        result.first_checks_ar = list(known["first_checks_ar"])
        result.first_checks_en = list(known["first_checks_en"])
    else:
        result.description_en = "Not in the built-in common-code database; structure decoded only."
        result.description_ar = "غير موجود في قاعدة الأكواد الشائعة المدمجة؛ تم فك البنية فقط."
        result.severity = "unknown"
        result.severity_ar = "غير محددة — تعتمد على وصف الكود في دليل السيارة"
    return result


def decode_many(codes) -> list:
    return [decode_code(c) for c in codes]


def read_codes_file(path) -> list:
    """قراءة أكواد من ملف نصي: كود في كل سطر، تجاهل الفارغ وأسطر #.
    تقبل أيضاً فواصل (مسافة/فاصلة/فاصلة منقوطة) داخل السطر."""
    text = Path(path).read_text(encoding="utf-8-sig")
    codes = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for token in re.split(r"[\s,;]+", line):
            if token:
                codes.append(token)
    return codes


def results_to_json(results) -> str:
    return json.dumps([r.to_dict() for r in results], ensure_ascii=False, indent=2)


def results_to_csv(results) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["code", "valid", "error", "system_en", "system_ar",
                     "code_type_en", "code_type_ar", "subsystem_en", "subsystem_ar",
                     "known", "description_en", "description_ar", "severity",
                     "severity_ar", "possible_causes_ar", "possible_causes_en",
                     "first_checks_ar", "first_checks_en"])
    for r in results:
        writer.writerow([r.code, r.valid, r.error, r.system_en, r.system_ar,
                         r.code_type_en, r.code_type_ar, r.subsystem_en, r.subsystem_ar,
                         r.known, r.description_en, r.description_ar, r.severity,
                         r.severity_ar, " | ".join(r.possible_causes_ar),
                         " | ".join(r.possible_causes_en),
                         " | ".join(r.first_checks_ar), " | ".join(r.first_checks_en)])
    return buf.getvalue()


def format_text(r: DecodedCode) -> str:
    if not r.valid:
        return f"{r.code or '(empty)'}: خطأ / Error: {r.error}"
    lines = [
        f"=== {r.code} ===",
        f"النظام / System: {r.system_ar} ({r.system_en})",
        f"نوع الكود / Type: {r.code_type_ar} ({r.code_type_en})",
        f"الفئة الفرعية / Subsystem: {r.subsystem_ar} ({r.subsystem_en})",
        f"الوصف / Description: {r.description_ar}",
        f"Description (EN): {r.description_en}",
        f"الخطورة التقريبية / Severity: {r.severity_ar} ({r.severity})",
    ]
    if r.possible_causes_ar:
        lines.append("أسباب محتملة / Possible causes:")
        lines += [f"  - {c}" for c in r.possible_causes_ar]
    if r.first_checks_ar:
        lines.append("خطوات فحص أولى / First checks:")
        lines += [f"  {i}. {s}" for i, s in enumerate(r.first_checks_ar, 1)]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="obd2-dtc-decoder",
        description=f"obd2-dtc-decoder v{__version__} — فك أكواد أعطال OBD-II | "
                    f"Developer: {DEVELOPER} | MIT License. "
                    "أمثلة: python obd2_dtc_decoder.py P0300 P0171 | "
                    "python obd2_dtc_decoder.py --file examples/codes.txt --format json")
    parser.add_argument("codes", nargs="*", help="كود أو أكثر، مثال: P0300 U0100")
    parser.add_argument("--file", "-f", help="ملف نصي: كود في كل سطر (# للتعليق)")
    parser.add_argument("--format", choices=["text", "json", "csv"], default="text",
                        help="صيغة الإخراج (الافتراضي text)")
    parser.add_argument("--output", "-o", help="كتابة النتيجة إلى ملف بدل الطباعة")
    parser.add_argument("--list", action="store_true",
                        help="عرض قائمة الأكواد الشائعة المدمجة")
    parser.add_argument("--version", action="version",
                        version=f"obd2-dtc-decoder {__version__} — Developer: {DEVELOPER}")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list:
        out = "\n".join(f"{c}  {KNOWN_CODES[c]['description_en']}"
                        for c in sorted(KNOWN_CODES))
        print(f"الأكواد الشائعة المدمجة ({len(KNOWN_CODES)}) / Built-in common codes:\n{out}")
        return 0
    codes = list(args.codes)
    if args.file:
        try:
            codes += read_codes_file(args.file)
        except OSError as exc:
            print(f"خطأ: تعذرت قراءة الملف {args.file!r}: {exc}", file=sys.stderr)
            return 2
    if not codes:
        parser.print_usage(sys.stderr)
        print("خطأ: أدخل كوداً واحداً على الأقل أو استخدم --file أو --list",
              file=sys.stderr)
        return 2
    results = decode_many(codes)
    if args.format == "json":
        out = results_to_json(results)
    elif args.format == "csv":
        out = results_to_csv(results)
    else:
        out = "\n\n".join(format_text(r) for r in results)
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"خطأ: تعذرت الكتابة إلى {args.output!r}: {exc}", file=sys.stderr)
            return 2
        print(f"تمت كتابة {len(results)} نتيجة إلى {args.output}")
    else:
        print(out)
    return 0 if all(r.valid for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
