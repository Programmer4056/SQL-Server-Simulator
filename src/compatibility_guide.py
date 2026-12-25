"""Built-in bilingual offline guide. Descriptions match the current engine."""
from version_info import APP_VERSION

def guide_html(lang='en'):
    if lang=='fa':
        return f"""<div dir="rtl" style="text-align:right">
<h2>راهنمای آموزشی شبیه‌ساز SQL Server — نسخه {APP_VERSION}</h2>
<p><b>نکته مهم:</b> موتور واقعی این برنامه SQLite است، نه Microsoft SQL Server.
محیط و برخی دستورها با الهام از SSMS طراحی شده‌اند؛ تمام T-SQL پشتیبانی نمی‌شود.</p>
<h3>۱. شروع، جدول و رکورد</h3>
<ul><li>از File → New Database یا Open Database فایل محلی با پسوند <span dir="ltr">.db</span> بسازید/باز کنید. فایل بومی <span dir="ltr">.bak</span> SQL Server قابل بازیابی نیست.</li>
<li>New Table و Relationship Wizard برای ساخت کلید اصلی و خارجی واقعی و شناسه خودکار کاربرد دارند. در رابطه ۱:۱، کلید اصلی والد را به FK یکتای فرزند متصل کنید؛ FK می‌تواند مستقل از PK فرزند یا به‌صورت PK مشترک باشد. مقادیر تکراری غیر NULL مجاز نیستند. اگر FK مستقل جدید باشد، برای جدول دارای رکورد ابتدا آن را اختیاری بسازید یا یک فیلد موجود با مقادیر معتبر را انتخاب کنید. هیچ رکوردی به‌طور خودکار تغییر نمی‌کند. در SQLite چند NULL در FK یکتا مجاز است؛ رفتار UNIQUE ساده تک‌ستونی در SQL Server می‌تواند متفاوت باشد و برای چند NULL معمولاً به ایندکس یکتای فیلترشده نیاز است. نوع داده‌های نمایشی شبیه SQL Server هستند، ولی قواعد و محدوده انواع SQLite با SQL Server کاملاً یکسان نیست. نوع‌های NVARCHAR(MAX)، VARCHAR(MAX) و VARBINARY(MAX) در CREATE TABLE ساده به فضای TEXT/BLOB تبدیل و با نام منطقی SQL Server نگهداری می‌شوند؛ MAX در اینجا حداکثر طول است، نه تابع تجمعی MAX(column). این نوع‌ها نمی‌توانند کلید اصلی باشند.</li>
<li>روی جدول در Object Explorer دوبار کلیک کنید. چند رکورد را با Ctrl انتخاب کنید و Delete یا گزینه حذف راست‌کلیک را بزنید؛ حذف نیاز به تأیید دارد.</li></ul>
<h3>۲. کوئری‌ها</h3>
<ul><li>New Query چند زبانه مستقل برای متن، فایل و نتایج هر کوئری دارد. F5 فقط متن زبانه فعال (یا بخش انتخاب‌شده) را اجرا می‌کند. در این نسخه همه زبانه‌ها از <b>پایگاه داده فعال مشترک</b> استفاده می‌کنند؛ قبل از اجرای دستورات تغییردهنده، اسم پایگاه داده را بررسی کنید.</li>
<li>Ctrl+S برای ذخیره فایل SQL و Ctrl+Shift+S برای نام دیگر. بازکردن فایل به‌خودی‌خود دستور را اجرا نمی‌کند. * کنار نام یعنی تغییرات ذخیره نشده.</li>
<li>SELECT، WHERE، JOIN، INSERT، UPDATE، DELETE، ORDER BY و GROUP BY در زیرمجموعه قابل اجرای SQLite هستند. ابتدا روی داده آزمایشی تمرین کنید.
برای محدودکردن سطرها، SELECT TOP با عدد صحیح در شبیه‌ساز ترجمه می‌شود. در SQLite نیز LIMIT قابل استفاده است. TOP PERCENT، WITH TIES و TOP در UNION/INTERSECT/EXCEPT پشتیبانی نمی‌شوند؛ TOP در تعریف View یا رویه/تابع تضمین نشده است.</li></ul>
<pre dir="ltr" style="text-align:left">-- Simulator or SQL Server (basic supported TOP)
SELECT TOP (5) * FROM dbo.Student ORDER BY ID;
-- Simulator / SQLite alternative
SELECT * FROM Student ORDER BY ID LIMIT 5;</pre>
<p>مثال بالا فرض می‌کند جدول Student و ستون ID وجود دارند. نام جدول و فیلد را مطابق پروژه خود تغییر دهید.
کوئری‌های نمونه MAX، MIN، SUM، AVG و COUNT روی ستون‌های عددی و فیلتر GROUP BY/HAVING بررسی شده‌اند. رفتار دقیق نوع داده و تبدیل نوع ممکن است بین دو موتور متفاوت باشد. MAX(*) معتبر نیست؛ برای MAX نام ستون داخل پرانتز بنویسید.</p>
<h3>۳. دستورهای ویژه T-SQL و پشتیبان‌گیری</h3>
<ul><li>CREATE DATABASE و USE به فایل‌های محلی همان پوشه تبدیل می‌شوند؛ GO در یک خط مستقل پایان دسته دستورات است، نه دستور موتور. GO با عدد تکرار پشتیبانی نمی‌شود.</li>
<li>ساختارهای ساده CREATE TABLE، IDENTITY و کلید خارجی تک‌ستونه به کلید اصلی در لایه سازگاری پشتیبانی محدود دارند. برای طراحی پیچیده‌تر از Wizard استفاده کنید.</li>
<li>VIEW، Stored Procedure و Scalar Function فقط در زیرمجموعه آموزشی پشتیبانی می‌شوند. ستون محاسباتی (Computed Column) در رابط و خروجی کامل پشتیبانی نمی‌شود؛ خروجی اسکریپت آن به جای حذف خاموش، با پیام خطا متوقف می‌شود. از عبارت SELECT یا View مناسب استفاده کنید. CREATE USER، GRANT و DENY تنها شبیه‌سازی فراداده‌اند؛ امنیت واقعی یا حساب ورود سرور ایجاد نمی‌کنند.</li>
<li>اسکریپت ساختار و داده تولیدشده توسط Generate Scripts را بدون ویرایش در زبانه SQL باز کنید و برای ایجاد یک فایل DB جدید F5 بزنید. در فایل دست‌نخورده، متن داده‌ها از جمله پایان‌خط‌های LF/CRLF/CR بدون تغییر بازیابی می‌شود؛ ویرایش دستی، متن را مطابق نمایش ویرایشگر تغییر می‌دهد. بازیابی فایل باینری SQL Server و قابلیت‌های کامل مدیریت سرور پشتیبانی نمی‌شوند.</li></ul>
<h3>۴. نمودار خوانا</h3>
<p>در Database Diagram روی Focus Diagram / نمای بزرگ نمودار کلیک کنید تا پنل‌های جانبی موقتاً بسته شوند.
Fit Diagram، بزرگ‌نمایی و Ctrl + چرخ ماوس برای نمایش و بررسی جداول‌اند. با Export Diagram (PNG/PDF)، نمودار فعلی شامل تمام جداول <b>قابل نمایش</b>، حتی خارج از قاب صفحه، ذخیره می‌شود. در صورت وجود جدول پنهان، ابتدا Reopen Tables / Show All Tables را بزنید. برای نمودار بزرگ، PDF برداری انتخاب بهتری است و هنگام زوم خوانا می‌ماند. اگر جدول‌ها هم‌پوشانی دارند، از Auto Layout استفاده کنید یا آنها را جابه‌جا کنید.</p>
<p><b>در پایان:</b> برای تحویل پروژه روی SQL Server واقعی، اسکریپت را در یک پایگاه آزمایشی SSMS بررسی کنید؛ خطای دستوری را معادل نتیجه موفق در نظر نگیرید.</p>
</div>"""
    return f"""<div dir="ltr" style="text-align:left">
<h2>SQL Server Simulator — compatibility and learning guide v{APP_VERSION}</h2>
<p><b>Important:</b> This is a SQLite-backed educational simulator inspired by SSMS, not Microsoft SQL Server. Only a subset of T-SQL is translated.</p>
<h3>1. Databases, tables and records</h3>
<ul><li>File → New / Open Database creates or opens a local <code>.db</code> file. Native SQL Server <code>.bak</code> backups are not supported.</li>
<li>New Table and Relationship Wizard create tables, identity values, and enforced primary/foreign keys. In 1:1, a UNIQUE child FK references the parent PK; choose a shared PK or a separate FK. Duplicate non-NULL child values are blocked. For a populated child, choose an existing valid field or create an optional FK. Records are never reassigned. SQLite permits multiple NULLs in a UNIQUE FK; a plain single-column SQL Server UNIQUE constraint permits only one NULL, unless uniqueness is implemented with a suitable filtered index. Displayed SQL Server-style data types are mapped onto SQLite; exact type/range rules can differ. Simple CREATE TABLE supports NVARCHAR(MAX), VARCHAR(MAX) and VARBINARY(MAX), stored as TEXT/BLOB with the original logical type. MAX here is a length specifier, distinct from MAX(column); these MAX types are not permitted in a primary key.</li>
<li>Double-click a table in Object Explorer. Ctrl-select records and use Delete or right-click Delete. Confirm the deletion before any rows are removed.</li></ul>
<h3>2. Queries</h3>
<ul><li>New Query creates an independent document, file and result view. F5 executes the active editor's selected text, or the whole editor when nothing is selected. All tabs use the <b>shared active database</b>; check its name before executing changes.</li>
<li>Ctrl+S saves SQL; Ctrl+Shift+S chooses another filename. Opening a SQL file does not run it. An asterisk marks unsaved edits.</li>
<li>SELECT, WHERE, JOIN, INSERT, UPDATE, DELETE, ORDER BY and GROUP BY are available via the SQLite SQL subset; test on sample data first. Basic SELECT TOP with an integer literal is translated for the simulator; SQLite LIMIT is also available. TOP PERCENT, WITH TIES and TOP within compound SELECT are not supported; TOP in stored module definitions is not guaranteed.</li></ul>
<pre>-- Simulator or SQL Server (basic supported TOP)
SELECT TOP (5) * FROM dbo.Student ORDER BY ID;
-- Simulator / SQLite alternative
SELECT * FROM Student ORDER BY ID LIMIT 5;</pre>
<p>These examples assume a Student table and ID column. Change the names for your project. Basic MAX, MIN, SUM, AVG and COUNT over numeric fields, including GROUP BY/HAVING, have regression tests. Type conversion and comparison rules may still differ between engines. MAX(*) is invalid; supply a column in parentheses.</p>
<h3>3. T-SQL compatibility and backups</h3>
<ul><li>CREATE DATABASE and USE operate on local project files in the same folder. Standalone GO separates batches; repeat counts are unsupported.</li>
<li>Simple CREATE TABLE, IDENTITY and single-column non-cascading FK-to-PK syntax have limited translation support; use design wizards for other designs.</li>
<li>Views, procedures and scalar functions are only an educational subset. Computed columns are not fully supported by the schema UI and script exporter; the exporter refuses these rather than silently dropping the definition. Use a SELECT expression or simple view. CREATE USER / GRANT / DENY are metadata simulations, not real authentication or authorization.</li>
<li>Generate Scripts can export schema and data. Open a self-contained export without editing and press F5 to restore into a new local database. An unchanged preview preserves exact data line endings (LF/CRLF/CR); manual edits use the editor's visible text. Native SQL Server backup files and full server administration are not supported.</li></ul>
<h3>4. Readable diagrams</h3>
<p>Click Focus Diagram to temporarily hide docked panels. Fit, zoom and Ctrl + mouse wheel help navigate. Export Diagram (PNG/PDF) saves the current visible diagram, including off-screen objects, at scene scale rather than screenshot size. Reopen Tables → Show All Tables first to include hidden tables. Vector PDF is recommended for large diagrams. For overlapping tables use Auto Layout or move them.</p>
<p><b>For real SQL Server coursework:</b> validate exported SQL in a disposable SQL Server database before submission. An unsupported syntax error is not successful execution.</p>
</div>"""
