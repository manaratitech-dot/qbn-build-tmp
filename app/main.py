"""دليل قطر للأعمال — Qatar Business Navigator
برنامج سطح مكتب يعرض الشركات مرتبة حسب القطاع. البيانات في Supabase ومحمية بتسجيل الدخول:
لا يرى البيانات إلا من أضافه المسؤول إلى قائمة الأعضاء."""
import os, re, sys, csv, time
import requests
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QUrl, QTimer
from PySide6.QtGui import QDesktopServices, QGuiApplication, QFont, QColor, QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QSplitter, QListWidget, QListWidgetItem,
    QTableView, QLineEdit, QComboBox, QCheckBox, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QTextBrowser,
    QFileDialog, QMessageBox, QHeaderView, QDialog, QTabWidget, QAbstractItemView, QFormLayout, QTableWidget,
    QTableWidgetItem, QInputDialog)

APP_AR, APP_EN, VERSION = 'دليل قطر للأعمال', 'Qatar Business Navigator', '2.0'
# مفتاح عام (publishable). الحماية الفعلية في قاعدة البيانات عبر سياسات RLS.
SUPABASE_URL = 'https://tdrevnhqzwxjecekgnjm.supabase.co'
SUPABASE_KEY = 'sb_publishable_YmrB-oPJ5bLE9iKz4_ZihQ_pfgsdE5U'
PAGE = 1000
ALL = 'كل القطاعات'
VERIFIED, VERIFIED_STATUS = '__verified__', 'مؤكد - وصل البريد'
# أقسام ردود الشركات من صفحة التأكيد: (المفتاح، العنوان، العمود، القيمة، اللون)
SPECIAL = [(VERIFIED, '✅ إيميلات مؤكدة', 'delivery_status', VERIFIED_STATUS, '#1E7B45'),
           ('__confirmed__', '👍 أكّدوا بياناتهم', 'response_status', 'أكّد بياناته', '#0066cc'),
           ('__corrected__', '✏️ طلبوا تعديل البيانات', 'response_status', 'طلب تعديل', '#B25E00'),
           ('__removed__', '🗑️ طلبوا الحذف', 'response_status', 'طلب الحذف / إلغاء الاشتراك', '#9A3B2E')]
SPECIAL_BY_KEY = {s[0]: s for s in SPECIAL}
TABLE_COLS = [('name', 'الاسم'), ('sector', 'القطاع'), ('cr', 'رقم السجل'), ('mobile', 'الجوال'),
              ('phone', 'الأرضي'), ('email', 'البريد'), ('municipality', 'البلدية'), ('confidence', 'الثقة')]
LABELS = {'category': 'الفئة', 'sector': 'القطاع', 'sector_src': 'مصدر التصنيف', 'cr': 'رقم السجل التجاري',
    'cr_match': 'درجة المطابقة مع السجل', 'name': 'الاسم', 'name_ar': 'الاسم بالعربية', 'trade_names': 'أسماء تجارية',
    'mobile': 'الجوال', 'mobile_other': 'جوالات أخرى', 'phone': 'هاتف أرضي', 'phone_extra': 'رقم إضافي من دليل الغرفة',
    'phone_shared': 'هاتف مشترك مع جهة أخرى', 'fax': 'فاكس', 'whatsapp': 'واتساب', 'email': 'البريد الإلكتروني',
    'email_check': 'فحص البريد', 'email_status': 'حالة إرسال البريد', 'email_status_at': 'تاريخ تأكيد البريد',
    'delivery_status': 'تسليم البريد (Resend)', 'campaign_sent_at': 'تاريخ إرسال الحملة', 'response_status': 'رد الشركة', 'response_at': 'تاريخ الرد', 'resp_name': 'الاسم الصحيح (من الشركة)', 'resp_email': 'البريد الصحيح (من الشركة)',
    'resp_phone': 'الهاتف الصحيح (من الشركة)', 'resp_notes': 'ملاحظات الشركة', 'email_other': 'إيميلات أخرى', 'website': 'الموقع', 'facebook': 'فيسبوك',
    'instagram': 'إنستغرام', 'x': 'إكس', 'linkedin': 'لينكدإن', 'tiktok': 'تيك توك', 'youtube': 'يوتيوب',
    'snapchat': 'سناب شات', 'pobox': 'صندوق البريد', 'activity': 'النشاط', 'legal_form': 'الشكل القانوني',
    'cr_expiry': 'انتهاء السجل', 'license_expiry': 'انتهاء الترخيص', 'licenses': 'تراخيص سارية',
    'municipality': 'البلدية', 'district': 'الحي', 'address': 'العنوان', 'confidence': 'درجة الثقة',
    'status': 'حالة البيانات', 'source': 'المصدر', 'notes': 'ملاحظات التحقق'}
LTR = {'cr', 'mobile', 'phone', 'email', 'mobile_other', 'phone_extra', 'phone_shared', 'fax', 'pobox', 'cr_expiry', 'license_expiry', 'email_other', 'resp_email', 'resp_phone'}
CONF_COLOR = {'عالية': '#1E7B45', 'متوسطة': '#A06A00', 'منخفضة': '#9A3B2E'}
MUNIS = ['Doha', 'Al Rayyan', 'Al Wakra', 'Al Daayen', 'Umm Slal', 'Al Khor and Al Thakhira', 'Al Sheehaniya', 'Al Shamal']


def resource(name):
    return os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), name)


class ApiError(Exception):
    pass


class Api:
    """اتصال بسيط بـ Supabase (Auth + REST)."""
    def __init__(self):
        self.s = requests.Session(); self.token = None; self.refresh = None; self.email = None; self.exp = 0

    def _h(self, extra=None):
        h = {'apikey': SUPABASE_KEY, 'Authorization': 'Bearer ' + (self.token or SUPABASE_KEY), 'Content-Type': 'application/json'}
        h.update(extra or {}); return h

    def _auth(self, path, body):
        r = self.s.post(f'{SUPABASE_URL}/auth/v1/{path}', json=body, headers=self._h(), timeout=30)
        d = r.json() if r.content else {}
        if r.status_code >= 400:
            raise ApiError(d.get('msg') or d.get('error_description') or d.get('message') or str(d))
        return d

    def _store(self, d):
        self.token, self.refresh = d['access_token'], d['refresh_token']
        self.email = d['user']['email'].lower(); self.exp = time.time() + d.get('expires_in', 3600) - 60

    def sign_in(self, email, pw): self._store(self._auth('token?grant_type=password', {'email': email, 'password': pw}))
    def sign_up(self, email, pw): return self._auth('signup', {'email': email, 'password': pw})
    def reset(self, email): return self._auth('recover', {'email': email})

    def recover_with_link(self, link, email=None):
        code = re.sub(r'\s', '', link)
        if email and re.fullmatch(r'\d{6,10}', code):
            self._store(self._auth('verify', {'type': 'recovery', 'email': email, 'token': code})); return
        m = re.search(r'token=([A-Za-z0-9_-]+)', link) or re.fullmatch(r'\s*([A-Za-z0-9_-]{20,})\s*', link)
        if not m: raise ApiError('الرابط غير صحيح. انسخ رابط الرسالة كاملاً.')
        self._store(self._auth('verify', {'type': 'recovery', 'token_hash': m.group(1)}))

    def set_password(self, pw):
        r = self.s.put(f'{SUPABASE_URL}/auth/v1/user', json={'password': pw}, headers=self._h(), timeout=30)
        if r.status_code >= 400:
            d = r.json() if r.content else {}
            raise ApiError(d.get('msg') or d.get('message') or str(d))

    def sign_out(self):
        try: self.s.post(f'{SUPABASE_URL}/auth/v1/logout', headers=self._h(), timeout=15)
        except Exception: pass
        self.token = self.refresh = self.email = None

    def _fresh(self):
        if self.refresh and time.time() > self.exp:
            self._store(self._auth('token?grant_type=refresh_token', {'refresh_token': self.refresh}))

    def req(self, method, path, params=None, body=None, headers=None):
        self._fresh()
        r = self.s.request(method, f'{SUPABASE_URL}/rest/v1/{path}', params=params, json=body, headers=self._h(headers), timeout=60)
        if r.status_code >= 400:
            try: m = r.json().get('message')
            except Exception: m = r.text
            raise ApiError(m)
        return r

    def rpc(self, fn): return self.req('POST', 'rpc/' + fn, body={}).json()

    def log(self, action):
        try: self.req('POST', 'qbn_audit', body={'action': action[:200]})
        except Exception: pass


def ask_err(parent, e):
    m = str(e)
    if 'Invalid login' in m: m = 'البريد أو كلمة المرور غير صحيحة.'
    elif 'not confirmed' in m.lower(): m = 'لم يتم تأكيد البريد بعد. افتح رسالة التأكيد في بريدك ثم حاول مجدداً.'
    elif 'expired' in m.lower() or 'invalid' in m.lower() and 'token' in m.lower(): m = 'الرمز غير صحيح أو انتهت صلاحيته. اطلب رمزاً جديداً.'
    elif 'same' in m.lower() and 'password' in m.lower(): m = 'كلمة المرور الجديدة يجب أن تختلف عن القديمة.'
    elif 'weak' in m.lower() or 'at least' in m.lower(): m = 'كلمة المرور ضعيفة. استخدم 8 أحرف على الأقل مع أرقام وحروف.'
    elif 'rate limit' in m.lower() or 'security purposes' in m.lower(): m = 'طلبات كثيرة خلال وقت قصير. انتظر قليلاً ثم حاول مرة أخرى.'
    elif 'Connection' in m or 'Max retries' in m: m = 'لا يوجد اتصال بالإنترنت أو الخادم غير متاح.'
    QMessageBox.warning(parent, 'خطأ', m)


class Login(QDialog):
    def __init__(self, api):
        super().__init__(); self.api = api
        self.setWindowTitle(f'{APP_AR} — تسجيل الدخول'); self.setLayoutDirection(Qt.RightToLeft); self.setMinimumWidth(420)
        t = QLabel(f'<h2>{APP_AR}</h2><p>سجّل الدخول للمتابعة</p>'); t.setAlignment(Qt.AlignCenter)
        self.email = QLineEdit(placeholderText='البريد الإلكتروني'); self.pw = QLineEdit(placeholderText='كلمة المرور')
        self.pw.setEchoMode(QLineEdit.Password); self.email.setLayoutDirection(Qt.LeftToRight); self.pw.setLayoutDirection(Qt.LeftToRight)
        f = QFormLayout(); f.addRow('البريد:', self.email); f.addRow('كلمة المرور:', self.pw)
        b1 = QPushButton('دخول'); b1.setDefault(True); b1.clicked.connect(self.login)
        b2 = QPushButton('إنشاء حساب'); b2.clicked.connect(self.signup)
        b3 = QPushButton('نسيت كلمة المرور'); b3.clicked.connect(self.forgot)
        h = QHBoxLayout(); [h.addWidget(b) for b in (b1, b2, b3)]
        note = QLabel('الدخول متاح فقط للحسابات التي يضيفها المسؤول.'); note.setStyleSheet('color:#666')
        l = QVBoxLayout(self); l.addWidget(t); l.addLayout(f); l.addLayout(h); l.addWidget(note)

    def creds(self):
        e, p = self.email.text().strip().lower(), self.pw.text()
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', e): QMessageBox.warning(self, 'تنبيه', 'اكتب بريداً صحيحاً.'); return None
        return e, p

    def login(self):
        c = self.creds()
        if not c: return
        try:
            self.api.sign_in(*c); self.enter()
        except Exception as e: ask_err(self, e)

    def enter(self):
        try:
            role = self.api.rpc('qbn_my_role')
            if not role:
                self.api.sign_out()
                QMessageBox.warning(self, 'غير مصرح', 'حسابك مسجل لكنه غير مضاف لقائمة المستخدمين. اطلب من المسؤول إضافتك.'); return
            self.role = role; self.api.log('login'); self.accept()
        except Exception as e: ask_err(self, e)

    def signup(self):
        c = self.creds()
        if not c: return
        if len(c[1]) < 8: QMessageBox.warning(self, 'تنبيه', 'كلمة المرور 8 أحرف على الأقل.'); return
        try:
            d = self.api.sign_up(*c)
            ids = d.get('identities', (d.get('user') or {}).get('identities'))
            if ids == []:
                QMessageBox.warning(self, 'البريد مسجل مسبقاً', 'هذا البريد لديه حساب من قبل.\n'
                    'إن نسيت كلمة المرور اضغط «نسيت كلمة المرور» لتعيين كلمة جديدة.'); return
            QMessageBox.information(self, 'تم', 'أُنشئ الحساب. افتح رسالة التأكيد في بريدك، ثم سجّل الدخول.\n'
                                    'لن ترى البيانات إلا إذا أضافك المسؤول.')
        except Exception as e: ask_err(self, e)

    def forgot(self):
        e = self.email.text().strip().lower()
        if not e: QMessageBox.warning(self, 'تنبيه', 'اكتب بريدك أولاً.'); return
        try: self.api.reset(e)
        except Exception as x: ask_err(self, x); return
        link, ok = QInputDialog.getText(self, 'تغيير كلمة المرور',
            'أُرسل رمز تحقق إلى بريدك.\nاكتب الرمز هنا:')
        if not ok or not link.strip(): return
        try: self.api.recover_with_link(link.strip(), e)
        except Exception as x: ask_err(self, x); return
        while True:
            p1, ok = QInputDialog.getText(self, 'كلمة مرور جديدة', 'اكتب كلمة المرور الجديدة (8 أحرف على الأقل):', QLineEdit.Password)
            if not ok: self.api.sign_out(); return
            p2, ok = QInputDialog.getText(self, 'كلمة مرور جديدة', 'أعد كتابتها للتأكيد:', QLineEdit.Password)
            if not ok: self.api.sign_out(); return
            if p1 != p2: QMessageBox.warning(self, 'تنبيه', 'كلمتا المرور غير متطابقتين.'); continue
            if len(p1) < 8: QMessageBox.warning(self, 'تنبيه', '8 أحرف على الأقل.'); continue
            try: self.api.set_password(p1); break
            except Exception as x: ask_err(self, x)
        QMessageBox.information(self, 'تم', 'تم تغيير كلمة المرور بنجاح.'); self.pw.setText(p1); self.enter()


class Admin(QDialog):
    def __init__(self, api, parent):
        super().__init__(parent); self.api = api
        self.setWindowTitle('لوحة المسؤول'); self.resize(760, 560); self.setLayoutDirection(Qt.RightToLeft)
        tabs = QTabWidget(); l = QVBoxLayout(self); l.addWidget(tabs)
        w = QWidget(); v = QVBoxLayout(w); self.tbl = QTableWidget(0, 3); self.tbl.setHorizontalHeaderLabels(['البريد', 'الصلاحية', 'أضافه'])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch); v.addWidget(self.tbl)
        h = QHBoxLayout()
        for t, fn in (('إضافة مستخدم', self.add), ('جعله مسؤولاً / مستخدماً', self.toggle), ('حذف', self.remove), ('تحديث', self.load)):
            b = QPushButton(t); b.clicked.connect(fn); h.addWidget(b)
        v.addLayout(h); v.addWidget(QLabel('المستخدم المضاف ينشئ حسابه بنفسه من شاشة الدخول ببريده نفسه، ثم يؤكد بريده.'))
        tabs.addTab(w, 'المستخدمون')
        self.audit = QTableWidget(0, 3); self.audit.setHorizontalHeaderLabels(['الوقت', 'البريد', 'العملية'])
        self.audit.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch); tabs.addTab(self.audit, 'سجل النشاط')
        self.load()

    def load(self):
        try:
            m = self.api.req('GET', 'qbn_members', {'select': '*', 'order': 'role,email'}).json()
            self.tbl.setRowCount(len(m))
            for i, r in enumerate(m):
                for j, k in enumerate(('email', 'role', 'added_by')):
                    self.tbl.setItem(i, j, QTableWidgetItem({'admin': 'مسؤول', 'viewer': 'مستخدم'}.get(r[k], r[k] or '')))
            a = self.api.req('GET', 'qbn_audit', {'select': '*', 'order': 'at.desc', 'limit': 500}).json()
            self.audit.setRowCount(len(a))
            for i, r in enumerate(a):
                for j, k in enumerate(('at', 'email', 'action')): self.audit.setItem(i, j, QTableWidgetItem((r[k] or '')[:19].replace('T', ' ') if k == 'at' else r[k]))
        except Exception as e: ask_err(self, e)

    def sel(self):
        i = self.tbl.currentRow(); return self.tbl.item(i, 0).text() if i >= 0 else None

    def add(self):
        e, ok = QInputDialog.getText(self, 'إضافة مستخدم', 'البريد الإلكتروني:')
        e = (e or '').strip().lower()
        if not ok or not e: return
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', e): QMessageBox.warning(self, 'تنبيه', 'بريد غير صحيح.'); return
        try: self.api.req('POST', 'qbn_members', body={'email': e, 'role': 'viewer', 'added_by': self.api.email}); self.api.log('add member ' + e); self.load()
        except Exception as x: ask_err(self, x)

    def toggle(self):
        e = self.sel()
        if not e: return
        role = 'viewer' if self.tbl.item(self.tbl.currentRow(), 1).text() == 'مسؤول' else 'admin'
        if e == self.api.email: QMessageBox.warning(self, 'تنبيه', 'لا يمكنك تغيير صلاحيتك.'); return
        try: self.api.req('PATCH', 'qbn_members', {'email': 'eq.' + e}, {'role': role}); self.api.log(f'set {e} {role}'); self.load()
        except Exception as x: ask_err(self, x)

    def remove(self):
        e = self.sel()
        if not e: return
        if e == self.api.email: QMessageBox.warning(self, 'تنبيه', 'لا يمكنك حذف نفسك.'); return
        if QMessageBox.question(self, 'تأكيد', f'حذف {e}؟ لن يستطيع الدخول للبيانات.') != QMessageBox.Yes: return
        try: self.api.req('DELETE', 'qbn_members', {'email': 'eq.' + e}); self.api.log('remove member ' + e); self.load()
        except Exception as x: ask_err(self, x)


class Model(QAbstractTableModel):
    def __init__(self):
        super().__init__(); self.rows = []

    def set_rows(self, rows):
        self.beginResetModel(); self.rows = rows; self.endResetModel()

    def rowCount(self, p=QModelIndex()): return len(self.rows)
    def columnCount(self, p=QModelIndex()): return len(TABLE_COLS)

    def data(self, i, role=Qt.DisplayRole):
        k = TABLE_COLS[i.column()][0]; v = self.rows[i.row()].get(k)
        if role == Qt.DisplayRole:
            return ('⁦' + v + '⁩') if v and k in LTR else (v or '')
        if role == Qt.ForegroundRole and k == 'confidence' and v in CONF_COLOR: return QColor(CONF_COLOR[v])
        return None

    def headerData(self, s, o, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and o == Qt.Horizontal: return TABLE_COLS[s][1]
        return None


class Main(QMainWindow):
    def __init__(self, api, role):
        super().__init__(); self.api = api; self.role = role
        self.setWindowTitle(f'{APP_AR} — {APP_EN}   ({api.email})   إصدار {build_no()}'); self.resize(1400, 860); self.setLayoutDirection(Qt.RightToLeft)
        self.timer = QTimer(self, singleShot=True, interval=500, timeout=self.refresh)
        self.search = QLineEdit(placeholderText='ابحث بالاسم أو رقم السجل أو الهاتف أو البريد…'); self.search.textChanged.connect(lambda: self.timer.start())
        self.muni = QComboBox(); self.conf = QComboBox(); self.cat = QComboBox()
        self.muni.addItems(['كل البلديات'] + MUNIS); self.conf.addItems(['كل درجات الثقة', 'عالية', 'متوسطة', 'منخفضة'])
        self.cat.addItems(['كل الفئات', 'شركة لها سجل تجاري', 'نشاط بلا رقم سجل', 'شركة من دليل غرفة قطر (بلا رقم سجل)'])
        self.has_phone = QCheckBox('له هاتف'); self.has_email = QCheckBox('له بريد'); self.has_cr = QCheckBox('له سجل تجاري')
        for w in (self.muni, self.conf, self.cat): w.currentIndexChanged.connect(self.refresh)
        for w in (self.has_phone, self.has_email, self.has_cr): w.stateChanged.connect(self.refresh)
        top = QHBoxLayout(); [top.addWidget(w) for w in (self.search, self.muni, self.conf, self.cat, self.has_phone, self.has_email, self.has_cr)]
        for t, fn in (('تصدير Excel / CSV', self.export), ('إحصاءات', self.stats)): b = QPushButton(t); b.clicked.connect(fn); top.addWidget(b)
        if role == 'admin': b = QPushButton('لوحة المسؤول'); b.clicked.connect(lambda: Admin(self.api, self).exec()); top.addWidget(b)
        b = QPushButton('خروج'); b.clicked.connect(self.logout); top.addWidget(b); top.setStretch(0, 3)

        self.sectors = QListWidget(); self.sectors.setMinimumWidth(230); self.sectors.currentRowChanged.connect(self.refresh)
        self.model = Model(); self.table = QTableView(); self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader(); hh.setSectionResizeMode(QHeaderView.Interactive)
        for c, wdt in enumerate((300, 150, 90, 120, 120, 200, 100, 70)): self.table.setColumnWidth(c, wdt)
        self.table.verticalHeader().hide(); self.table.selectionModel().currentRowChanged.connect(self.show_card)
        self.card = QTextBrowser(); self.card.setOpenExternalLinks(True); self.card.setMinimumWidth(380)
        btns = QHBoxLayout(); self.btn = {}
        for k, t in (('copy', 'نسخ الرقم'), ('wa', 'واتساب'), ('web', 'الموقع'), ('mail', 'إرسال بريد')):
            b = QPushButton(t); b.clicked.connect(lambda _, k=k: self.action(k)); btns.addWidget(b); self.btn[k] = b
        right = QWidget(); rl = QVBoxLayout(right); rl.addWidget(self.card); rl.addLayout(btns)
        nav = QHBoxLayout(); self.prev = QPushButton('السابق'); self.next = QPushButton('التالي'); self.count = QLabel()
        self.prev.clicked.connect(lambda: self.page(-1)); self.next.clicked.connect(lambda: self.page(1))
        nav.addWidget(self.count); nav.addStretch(); nav.addWidget(self.prev); nav.addWidget(self.next)
        split = QSplitter(); split.addWidget(self.sectors); split.addWidget(self.table); split.addWidget(right); split.setSizes([240, 760, 400])
        w = QWidget(); l = QVBoxLayout(w); l.addLayout(top); l.addWidget(split, 1); l.addLayout(nav)
        self.setCentralWidget(w); self.current = None; self.offset = 0; self.total = 0
        self.load_sectors(); self.refresh()

    def load_sectors(self):
        try: rows = self.api.rpc('qbn_sector_counts')
        except Exception as e: ask_err(self, e); rows = []
        self.sectors.blockSignals(True); self.sectors.clear()
        self.sectors.addItem(f"{ALL}  ({sum(r['n'] for r in rows):,})")
        for key, title, col, val, color in SPECIAL:
            try:
                r = self.api.req('GET', 'qbn_companies', {'select': 'id', col: 'eq.' + val, 'limit': 1}, headers={'Prefer': 'count=exact'})
                nv = int(r.headers.get('Content-Range', '*/0').split('/')[-1] or 0)
            except Exception: nv = 0
            if key != VERIFIED and not nv: continue
            it = QListWidgetItem(f"{title}  ({nv:,})"); it.setData(Qt.UserRole, key)
            it.setForeground(QColor(color)); f = it.font(); f.setBold(True); it.setFont(f); self.sectors.addItem(it)
        for r in sorted(rows, key=lambda r: (r['sector'] == 'غير مصنف', -r['n'])):
            it = QListWidgetItem(f"{r['sector']}  ({r['n']:,})"); it.setData(Qt.UserRole, r['sector']); self.sectors.addItem(it)
        self.sectors.setCurrentRow(0); self.sectors.blockSignals(False)

    def params(self):
        p = []
        it = self.sectors.currentItem()
        if it and it.data(Qt.UserRole) in SPECIAL_BY_KEY:
            s = SPECIAL_BY_KEY[it.data(Qt.UserRole)]; p.append((s[2], 'eq.' + s[3]))
        elif it and it.data(Qt.UserRole): p.append(('sector', 'eq.' + it.data(Qt.UserRole)))
        for box, col in ((self.muni, 'municipality'), (self.conf, 'confidence'), (self.cat, 'category')):
            if box.currentIndex() > 0: p.append((col, 'eq.' + box.currentText()))
        if self.has_phone.isChecked(): p.append(('or', '(mobile.not.is.null,phone.not.is.null,whatsapp.not.is.null)'))
        if self.has_email.isChecked(): p.append(('email', 'not.is.null'))
        if self.has_cr.isChecked(): p.append(('cr', 'not.is.null'))
        for t in self.search.text().lower().replace('+974', ' ').split():
            t = re.sub(r'[*,()"%]', '', t)
            if t: p.append(('search', f'ilike.*{t}*'))
        return p

    def fetch(self, select, offset, limit, count=False):
        p = self.params() + [('select', select), ('order', 'confidence.asc,name.asc'), ('offset', offset), ('limit', limit)]
        r = self.api.req('GET', 'qbn_companies', p, headers={'Prefer': 'count=exact'} if count else None)
        total = int(r.headers.get('Content-Range', '*/0').split('/')[-1] or 0) if count else None
        return r.json(), total

    def refresh(self):
        self.offset = 0; self.load_page()

    def page(self, d):
        self.offset = max(0, min(self.offset + d * PAGE, max(0, self.total - 1))); self.load_page()

    def load_page(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try: rows, self.total = self.fetch('id,' + ','.join(c for c, _ in TABLE_COLS), self.offset, PAGE, True)
        except Exception as e: rows, self.total = [], 0; ask_err(self, e)
        finally: QApplication.restoreOverrideCursor()
        rank = {'عالية': 0, 'متوسطة': 1, 'منخفضة': 2}
        rows.sort(key=lambda r: (rank.get(r.get('confidence'), 3), (r.get('name') or '').lower()))
        self.model.set_rows(rows)
        a, b = (self.offset + 1, self.offset + len(rows)) if rows else (0, 0)
        self.count.setText(f'النتائج: {self.total:,}   (المعروض {a:,}–{b:,})')
        self.prev.setEnabled(self.offset > 0); self.next.setEnabled(self.offset + PAGE < self.total)
        if rows: self.table.selectRow(0); self.show_card(self.model.index(0, 0))
        else: self.card.setHtml('<p>لا توجد نتائج.</p>'); self.current = None

    def show_card(self, cur, prev=None):
        if not cur.isValid() or cur.row() >= len(self.model.rows): return
        try: r = self.api.req('GET', 'qbn_companies', {'id': f"eq.{self.model.rows[cur.row()]['id']}", 'select': '*'}).json()[0]
        except Exception as e: ask_err(self, e); return
        self.current = r; h = [f"<h2>{r.get('name') or ''}</h2>"]
        if r.get('name_ar') and r['name_ar'] != r.get('name'): h.append(f"<h3>{r['name_ar']}</h3>")
        for k, lab in LABELS.items():
            v = r.get(k)
            if not v or k in ('name', 'name_ar'): continue
            if k in ('email_status_at', 'response_at', 'campaign_sent_at'): v = str(v)[:16].replace('T', ' ')
            if k in ('website', 'facebook', 'instagram', 'x', 'linkedin', 'tiktok', 'youtube', 'snapchat', 'whatsapp') and str(v).startswith('http'):
                v = f'<a href="{v}">{v}</a>'
            if k in LTR: h.append(f'<p><b>{lab}:</b></p><p dir="ltr" align="right">{v}</p>'); continue
            h.append(f'<p><b>{lab}:</b> {v}</p>')
        self.card.setHtml('<div dir="rtl" style="font-size:13px">' + ''.join(h) + '</div>')
        self.btn['wa'].setEnabled(bool(r.get('whatsapp') or r.get('mobile'))); self.btn['web'].setEnabled(bool(r.get('website')))
        self.btn['mail'].setEnabled(bool(r.get('email'))); self.btn['copy'].setEnabled(bool(r.get('mobile') or r.get('phone')))

    def action(self, k):
        r = self.current
        if not r: return
        num = (r.get('mobile') or r.get('phone') or '').split(',')[0].strip()
        if k == 'copy': QGuiApplication.clipboard().setText(num); self.statusBar().showMessage(f'نُسخ {num}', 3000)
        elif k == 'wa': QDesktopServices.openUrl(QUrl(r.get('whatsapp') or 'https://wa.me/' + re.sub(r'\D', '', r.get('mobile') or '')))
        elif k == 'web': u = r['website']; QDesktopServices.openUrl(QUrl(u if u.startswith('http') else 'http://' + u))
        elif k == 'mail': QDesktopServices.openUrl(QUrl('mailto:' + r['email']))

    def export(self):
        if self.total > 20000 and QMessageBox.question(self, 'تأكيد', f'ستُصدّر {self.total:,} جهة. متابعة؟') != QMessageBox.Yes: return
        f, _ = QFileDialog.getSaveFileName(self, 'تصدير', 'companies.xlsx', 'Excel (*.xlsx);;CSV (*.csv)')
        if not f: return
        QApplication.setOverrideCursor(Qt.WaitCursor); rows = []
        try:
            while True:
                part, _ = self.fetch('*', len(rows), PAGE)
                rows += part
                if len(part) < PAGE: break
        except Exception as e: QApplication.restoreOverrideCursor(); ask_err(self, e); return
        QApplication.restoreOverrideCursor()
        keys = list(LABELS); head = [LABELS[k] for k in keys]; data = [[r.get(k) for k in keys] for r in rows]
        if f.lower().endswith('.csv'):
            with open(f, 'w', newline='', encoding='utf-8-sig') as fh: csv.writer(fh).writerows([head] + data)
        else:
            from openpyxl import Workbook
            wb = Workbook(write_only=True); ws = wb.create_sheet('الشركات'); ws.sheet_view.rightToLeft = True; ws.append(head)
            for d in data: ws.append(d)
            wb.save(f)
        self.api.log(f'export {len(rows)} rows')
        QMessageBox.information(self, 'تم', f'صُدّرت {len(rows):,} جهة إلى\n{f}')

    def stats(self):
        d = QDialog(self); d.setWindowTitle('إحصاءات'); d.resize(600, 600); d.setLayoutDirection(Qt.RightToLeft)
        tb = QTextBrowser(); QVBoxLayout(d).addWidget(tb)
        try: rows = self.api.rpc('qbn_sector_counts')
        except Exception as e: ask_err(self, e); return
        t = ''.join(f"<tr><td>{r['sector']}</td><td>{r['n']:,}</td></tr>" for r in rows)
        tb.setHtml(f'<table dir="rtl" border="1" cellpadding="6" style="border-collapse:collapse"><tr><th>القطاع</th><th>العدد</th></tr>{t}'
                   f"<tr><th>الإجمالي</th><th>{sum(r['n'] for r in rows):,}</th></tr></table>")
        d.exec()

    def logout(self):
        self.api.log('logout'); self.api.sign_out(); self.close(); QApplication.instance().exit(1)

    def closeEvent(self, e):
        if self.api.token: self.api.sign_out()
        super().closeEvent(e)


UPDATE_API = 'https://api.github.com/repos/manaratitech-dot/qbn-build-tmp/releases/latest'


def build_no():
    try: return int(open(resource('build.txt')).read().strip())
    except Exception: return 0


def check_update():
    """يفحص GitHub عند التشغيل. إن وُجدت نسخة أحدث ينزّلها ويستبدل البرنامج ثم يعيد تشغيله."""
    if not getattr(sys, 'frozen', False) or sys.platform != 'win32': return
    try:
        rel = requests.get(UPDATE_API, timeout=8).json()
        new = int(str(rel.get('tag_name', 'b0')).lstrip('bv') or 0)
        if new <= build_no(): return
        url = next(a['browser_download_url'] for a in rel.get('assets', []) if a['name'].lower().endswith('.exe'))
    except Exception: return
    from PySide6.QtWidgets import QProgressDialog
    dlg = QProgressDialog(f'يتم تنزيل التحديث رقم {new}…', None, 0, 100); dlg.setWindowTitle(APP_AR)
    dlg.setLayoutDirection(Qt.RightToLeft); dlg.setMinimumDuration(0); dlg.setValue(0); QApplication.processEvents()
    exe = sys.executable; tmp = exe + '.new'
    try:
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status(); total = int(r.headers.get('Content-Length', 0)) or 1; done = 0
            with open(tmp, 'wb') as f:
                for ch in r.iter_content(1 << 16):
                    f.write(ch); done += len(ch); dlg.setValue(min(99, done * 100 // total)); QApplication.processEvents()
        if os.path.getsize(tmp) < 10_000_000: raise ValueError('ملف ناقص')
    except Exception as e:
        dlg.close()
        try: os.remove(tmp)
        except Exception: pass
        QMessageBox.warning(None, APP_AR, f'تعذّر تنزيل التحديث، سيعمل البرنامج بالنسخة الحالية.\n{e}'); return
    bat = os.path.join(os.environ.get('TEMP', os.path.dirname(exe)), 'qbn_update.bat')
    with open(bat, 'w', encoding='utf-8') as f:
        f.write(f'@echo off\r\nchcp 65001 >nul\r\n:w\r\ntimeout /t 1 /nobreak >nul\r\n'
                f'move /y "{tmp}" "{exe}" >nul 2>nul || goto w\r\nstart "" "{exe}"\r\ndel "%~f0"\r\n')
    import subprocess
    subprocess.Popen(['cmd', '/c', bat], creationflags=0x08000000)
    sys.exit(0)


def main():
    app = QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft)
    app.setFont(QFont('Segoe UI' if sys.platform == 'win32' else 'Arial', 10))
    if os.path.exists(resource('icon.ico')): app.setWindowIcon(QIcon(resource('icon.ico')))
    check_update()
    while True:
        api = Api(); dlg = Login(api)
        if dlg.exec() != QDialog.Accepted: sys.exit(0)
        w = Main(api, dlg.role); w.show()
        if app.exec() != 1: break  # 1 = خروج من الحساب والعودة لشاشة الدخول


if __name__ == '__main__':
    main()
