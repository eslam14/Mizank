const { app, BrowserWindow, Menu, shell, dialog } = require('electron');
const path = require('path');
const crypto = require('crypto');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');

const SITE = 'https://aboessa.cc/';
app.setAppUserModelId('app.mizanik.desktop');

const cfgFile = path.join(app.getPath('userData'), 'config.json');
const cfg = () => { try { return JSON.parse(fs.readFileSync(cfgFile, 'utf8')); } catch (e) { return {}; } };
const saveCfg = (o) => { try { fs.mkdirSync(path.dirname(cfgFile), { recursive: true }); fs.writeFileSync(cfgFile, JSON.stringify({ ...cfg(), ...o })); } catch (e) {} };

// طباعة مباشرة على الطابعة الافتراضية بدون نافذة (اختياري من القائمة)
if (cfg().direct) app.commandLine.appendSwitch('kiosk-printing');

if (!app.requestSingleInstanceLock()) { app.quit(); }


// وسيط الكاميرات والنسخ الاحتياطي (PowerShell) — بيتنسخ جنب بيانات البرنامج ويشتغل مخفي مع البرنامج ومع ويندوز
function startHelper() {
  if (process.platform !== 'win32') return;
  try {
    const src = app.isPackaged ? path.join(process.resourcesPath, 'helper') : path.join(__dirname, 'helper');
    const dst = path.join(app.getPath('userData'), 'Cameras');
    fs.mkdirSync(dst, { recursive: true });
    let h = crypto.createHash('sha1');
    for (const f of fs.readdirSync(src).sort()) {
      h.update(fs.readFileSync(path.join(src, f)));
    }
    const ver = h.digest('hex');
    const changed = cfg().helperVer !== ver;
    if (changed) {
      // وقف النسخة القديمة من الوسيط عشان تتحمّل الجديدة
      try {
        execFileSync('powershell.exe', ['-NoProfile', '-WindowStyle', 'Hidden', '-Command',
          "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match 'CameraHelper|Relay\\.ps1' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
          { windowsHide: true, timeout: 15000 });
      } catch (e) {}
      for (const f of fs.readdirSync(src)) { try { fs.copyFileSync(path.join(src, f), path.join(dst, f)); } catch (e) {} }
      saveCfg({ helperVer: ver });
    }
    const vbs = path.join(dst, 'Start-Hidden.vbs');
    spawn('wscript.exe', [vbs], { detached: true, stdio: 'ignore', windowsHide: true }).unref();
    if (!cfg().startupLink) {
      const lnk = path.join(app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Startup', 'Mizanik Cameras.lnk');
      const ok = shell.writeShortcutLink(lnk, 'create', {
        target: path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'wscript.exe'),
        args: '"' + vbs + '"', cwd: dst, description: 'Mizanik camera + backup helper'
      });
      if (ok) saveCfg({ startupLink: true });
    }
  } catch (e) {}
}

let win = null;

function build() {
  win = new BrowserWindow({
    width: 1280, height: 800, show: false, autoHideMenuBar: true,
    title: 'ميزانك', icon: path.join(__dirname, 'icon.png'),
    webPreferences: { contextIsolation: true, sandbox: true, spellcheck: false }
  });
  win.maximize();
  win.once('ready-to-show', () => win.show());

  const ses = win.webContents.session;
  ses.setPermissionRequestHandler((wc, perm, cb) => cb(true));
  ses.setPermissionCheckHandler(() => true);
  ses.setDevicePermissionHandler(() => true);

  // الميزان RS232 عبر Web Serial: لو فيه أكتر من منفذ يسأل مرة
  ses.on('select-serial-port', async (event, ports, wc, cb) => {
    event.preventDefault();
    if (!ports.length) return cb('');
    const last = cfg().port;
    let pick = ports.find((p) => p.portId === last) || (ports.length === 1 ? ports[0] : null);
    if (!pick) {
      const r = await dialog.showMessageBox(win, {
        type: 'question', title: 'اختيار منفذ الميزان', message: 'اختار المنفذ المتصل بالميزان',
        buttons: ports.map((p) => (p.displayName || p.portName || p.portId) + ' (' + p.portName + ')').concat(['إلغاء']),
        cancelId: ports.length
      });
      if (r.response >= ports.length) return cb('');
      pick = ports[r.response];
    }
    saveCfg({ port: pick.portId });
    cb(pick.portId);
  });

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\/(wa\.me|api\.whatsapp\.com|web\.whatsapp\.com)/i.test(url) || !url.startsWith(SITE)) { shell.openExternal(url); return { action: 'deny' }; }
    return { action: 'allow' };
  });

  win.webContents.on('did-fail-load', (e, code, desc, url, isMain) => {
    if (isMain && code !== -3) win.loadFile(path.join(__dirname, 'offline.html'));
  });

  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'ميزانك', submenu: [
      { label: 'إعادة تحميل', accelerator: 'F5', click: () => win.webContents.reload() },
      { label: 'تحديث كامل (مسح الكاش)', accelerator: 'CmdOrCtrl+Shift+R', click: async () => { await win.webContents.session.clearCache(); win.loadURL(SITE); } },
      { type: 'separator' },
      { label: 'تكبير', accelerator: 'CmdOrCtrl+=', click: () => win.webContents.setZoomLevel(win.webContents.getZoomLevel() + 0.5) },
      { label: 'تصغير', accelerator: 'CmdOrCtrl+-', click: () => win.webContents.setZoomLevel(win.webContents.getZoomLevel() - 0.5) },
      { label: 'الحجم الطبيعي', accelerator: 'CmdOrCtrl+0', click: () => win.webContents.setZoomLevel(0) },
      { label: 'ملء الشاشة', accelerator: 'F11', click: () => win.setFullScreen(!win.isFullScreen()) },
      { type: 'separator' },
      { label: 'طباعة مباشرة بدون نافذة (على الطابعة الافتراضية)', type: 'checkbox', checked: !!cfg().direct,
        click: (m) => { saveCfg({ direct: m.checked }); app.relaunch(); app.exit(0); } },
      { type: 'separator' },
      { label: 'خروج', accelerator: 'Alt+F4', click: () => app.quit() }
    ] }
  ]));

  win.loadURL(SITE);
}

app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.whenReady().then(() => { startHelper(); build(); });
app.on('window-all-closed', () => app.quit());
