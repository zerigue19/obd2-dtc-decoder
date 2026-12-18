# obd2-dtc-decoder — فك أكواد أعطال OBD-II

**Developer: Zeraig Amine** · MIT License · Python 3 (standard library only, no network)

أداة محلية لفك بنية كود عطل OBD-II (النظام P/C/B/U، نوع الكود، الفئة الفرعية)
وعرض وصف عربي/إنجليزي وأسباب محتملة وخطوات فحص أولى ودرجة خطورة تقريبية
لـ 41 كوداً شائعاً مدمجاً. الكود الصالح البنية وغير الموجود في القاعدة يُفك
بنيوياً فقط مع تنبيه صريح.

A local tool that decodes OBD-II DTC structure (P/C/B/U system, code type,
subsystem) and shows Arabic/English descriptions, possible causes, ordered
first checks and approximate severity for 41 built-in common codes. A
structurally valid code outside the database is decoded structurally only,
with an explicit notice.

> ملاحظة / Note: الوصف العام لا يغني عن دليل صيانة السيارة المحددة؛ أكواد
> المصنّع قد تختلف دلالتها بين الشركات، والخطورة تقديرية.
> Generic descriptions do not replace the vehicle-specific service manual;
> manufacturer codes may differ between makes, and severity is approximate.

## التشغيل / Usage

```bash
# كود واحد / single code
python obd2_dtc_decoder.py P0300

# عدة أكواد / multiple codes
python obd2_dtc_decoder.py P0171 U0100

# إدخال دفعي من ملف + تصدير JSON / batch file + JSON export
python obd2_dtc_decoder.py --file examples/codes.txt --format json --output result.json

# تصدير CSV / CSV export
python obd2_dtc_decoder.py P0171 U0100 --format csv

# قائمة الأكواد المدمجة / list built-in codes
python obd2_dtc_decoder.py --list

# واجهة رسومية بسيطة (Tkinter) / simple GUI
python gui.py
```

مثال مخرجات مجرّب فعلياً / Tested example output:

```text
$ python obd2_dtc_decoder.py P0300
=== P0300 ===
النظام / System: مجموعة نقل الحركة (المحرك وناقل الحركة) (Powertrain)
نوع الكود / Type: عام قياسي (SAE) (Generic (SAE))
الفئة الفرعية / Subsystem: نظام الإشعال / الاحتراق الخاطئ (Misfire) (Ignition system / misfire)
الوصف / Description: احتراق خاطئ عشوائي/في أسطوانات متعددة
Description (EN): Random / Multiple Cylinder Misfire Detected
الخطورة التقريبية / Severity: حرجة — تجنب القيادة حتى الفحص (critical)
أسباب محتملة / Possible causes:
  - شمعات/ملفات إشعال ضعيفة
  - تسرب هواء أو ضغط وقود منخفض
  - انخفاض ضغط الأسطوانات (Compression)
خطوات فحص أولى / First checks:
  1. تجنب القيادة الطويلة لحماية المحفز
  2. افحص الشمعات والملفات
  3. راجع بيانات الاحتراق الخاطئ لكل أسطوانة وتصحيحات الوقود
```

ملف الإدخال الدفعي: كود في كل سطر، أسطر `#` تعليقات، وتقبل الفواصل
(مسافة/فاصلة). كود غير صالح يعطي رسالة خطأ واضحة وكود خروج 2.
Batch input: one code per line, `#` comments, space/comma separators also
accepted. An invalid code prints a clear error and exits with code 2.

## الاختبارات / Tests

```bash
python -m unittest discover -s tests -v
# Ran 15 tests — OK
```

## البنية / Structure

```text
obd2_dtc_decoder.py   # المنطق + قاعدة الأكواد + CLI / logic, database, CLI
gui.py                # واجهة Tkinter بسيطة / simple Tkinter GUI
tests/test_decoder.py # اختبارات unittest
examples/codes.txt    # مثال إدخال دفعي / batch input example
LICENSE               # MIT — Zeraig Amine
```

## حدود صريحة / Limitations

- القاعدة 41 كوداً شائعاً فقط، وليست قاعدة شاملة لكل الأكواد أو المصنّعين.
  Only 41 common codes, not an exhaustive or manufacturer database.
- الفئات الفرعية مفصلة لأكواد P؛ لأنظمة C/B/U وصف فرعي عام مع إحالة للدليل.
  Subsystems are detailed for P codes; C/B/U get a general subsystem note.
- لا اتصال بجهاز فحص أو سيارة؛ إدخال الأكواد يدوي/من ملف فقط.
  No scan-tool or vehicle connection; codes are entered manually or by file.
