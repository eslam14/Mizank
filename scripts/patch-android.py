# يعدّل مشروع الأندرويد بعد cap add: صلاحيات الكاميرا + جسر الطباعة (window.print) + اسم التطبيق
import re,glob,os
man='android/app/src/main/AndroidManifest.xml'
s=open(man,encoding='utf-8').read()
for perm in ['android.permission.CAMERA','android.permission.INTERNET','android.permission.ACCESS_NETWORK_STATE','android.permission.BLUETOOTH_CONNECT']:
    if perm not in s:
        s=s.replace('<application','<uses-permission android:name="%s" />\n    <application'%perm,1)
if 'android.permission.BLUETOOTH"' not in s:
    s=s.replace('<application','<uses-permission android:name="android.permission.BLUETOOTH" android:maxSdkVersion="30" />\n    <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30" />\n    <application',1)
if 'android.hardware.camera' not in s:
    s=s.replace('<application','<uses-feature android:name="android.hardware.camera" android:required="false" />\n    <application',1)
open(man,'w',encoding='utf-8').write(s)
main=glob.glob('android/app/src/main/java/**/MainActivity.java',recursive=True)[0]
pkg=re.search(r'package\s+([\w.]+);',open(main).read()).group(1)
d=os.path.dirname(main)
open(main,'w',encoding='utf-8').write('''package %s;

import android.os.Bundle;
import android.webkit.WebSettings;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (this.bridge != null && this.bridge.getWebView() != null) {
            this.bridge.getWebView().addJavascriptInterface(new PrintBridge(this, this.bridge.getWebView()), "AndroidPrint");
            WebSettings st = this.bridge.getWebView().getSettings();
            st.setMediaPlaybackRequiresUserGesture(false);
        }
    }
}
''' % pkg)
open(os.path.join(d,'PrintBridge.java'),'w',encoding='utf-8').write(('''package %s;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothSocket;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbManager;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;
import com.hoho.android.usbserial.driver.UsbSerialDriver;
import com.hoho.android.usbserial.driver.UsbSerialPort;
import com.hoho.android.usbserial.driver.UsbSerialProber;
import java.util.List;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Build;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.OutputStream;
import java.util.Set;
import java.util.UUID;

public class PrintBridge {
    private final Activity activity;
    private final WebView webView;
    public PrintBridge(Activity a, WebView w) { activity = a; webView = w; }

    @JavascriptInterface
    public String appVersion() { return "__BUILD__"; }

    @JavascriptInterface
    public void openUrl(final String url) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    android.content.Intent i = new android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(url));
                    i.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                } catch (Exception ignore) {}
            }
        });
    }

    @JavascriptInterface
    public void print() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                PrintManager pm = (PrintManager) activity.getSystemService(Context.PRINT_SERVICE);
                PrintDocumentAdapter adapter = webView.createPrintDocumentAdapter("Mizanik");
                pm.print("Mizanik", adapter, new PrintAttributes.Builder().build());
            }
        });
    }

    private boolean hasBtPerm() {
        if (Build.VERSION.SDK_INT < 31) return true;
        return activity.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    /** قائمة أجهزة البلوتوث المقترنة (JSON) */
    @JavascriptInterface
    public String btList() {
        try {
            JSONObject out = new JSONObject();
            if (!hasBtPerm()) {
                activity.requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 7001);
                out.put("perm", true);
                return out.toString();
            }
            BluetoothAdapter ad = BluetoothAdapter.getDefaultAdapter();
            if (ad == null) { out.put("err", "الموبايل مفيهوش بلوتوث"); return out.toString(); }
            if (!ad.isEnabled()) { out.put("err", "شغّل البلوتوث الأول"); return out.toString(); }
            JSONArray arr = new JSONArray();
            Set<BluetoothDevice> bonded = ad.getBondedDevices();
            for (BluetoothDevice d : bonded) {
                JSONObject o = new JSONObject();
                o.put("name", d.getName());
                o.put("address", d.getAddress());
                arr.put(o);
            }
            out.put("devices", arr);
            return out.toString();
        } catch (Exception e) {
            return "{\\"err\\":\\"" + String.valueOf(e.getMessage()).replace("\\"", "'") + "\\"}";
        }
    }

    private BluetoothSocket openSock(BluetoothDevice dev) throws Exception {
        UUID spp = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB");
        Exception last = null;
        for (int k = 0; k < 3; k++) {
            BluetoothSocket s = null;
            try {
                if (k == 0) s = dev.createRfcommSocketToServiceRecord(spp);
                else if (k == 1) s = dev.createInsecureRfcommSocketToServiceRecord(spp);
                else s = (BluetoothSocket) dev.getClass().getMethod("createRfcommSocket", new Class[]{int.class}).invoke(dev, 1);
                s.connect();
                return s;
            } catch (Exception e) {
                last = e;
                try { if (s != null) s.close(); } catch (Exception ignore) {}
                Thread.sleep(300);
            }
        }
        throw new Exception("تعذر الاتصال بالطابعة: " + (last == null ? "" : String.valueOf(last.getMessage())));
    }

    /** طباعة نص بسيط (اختبار الاتصال) */
    @JavascriptInterface
    public void btText(final String address) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                String err = null;
                BluetoothSocket sock = null;
                try {
                    if (!hasBtPerm()) throw new Exception("صلاحية البلوتوث مش مفعّلة");
                    BluetoothAdapter ad = BluetoothAdapter.getDefaultAdapter();
                    if (ad == null || !ad.isEnabled()) throw new Exception("شغّل البلوتوث الأول");
                    sock = openSock(ad.getRemoteDevice(address));
                    OutputStream os = sock.getOutputStream();
                    os.write(new byte[]{0x1B, 0x40});
                    Thread.sleep(150);
                    os.write("\\r\\nMIZANIK - TEST OK\\r\\n--------------------------------\\r\\nBluetooth text print works\\r\\n\\r\\n\\r\\n\\r\\n".getBytes("US-ASCII"));
                    os.write(new byte[]{0x1D, 0x56, 0x42, 0x00});
                    os.flush();
                    Thread.sleep(2000);
                } catch (Exception e) {
                    err = e.getMessage() == null ? e.toString() : e.getMessage();
                } finally {
                    try { if (sock != null) sock.close(); } catch (Exception ignore) {}
                }
                done(err);
            }
        }).start();
    }

    private void done(final String fe) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                webView.evaluateJavascript("window.__btDone&&window.__btDone(" + (fe == null) + "," + JSONObject.quote(fe == null ? "" : fe) + ")", null);
            }
        });
    }

    @JavascriptInterface
    public void btPrint(String address, String imgsJson, int dots) { btPrint2(address, imgsJson, dots, "escpos"); }

    /** طباعة صور PNG (Base64) — mode: escpos | escstar | cpcl | tspl */
    @JavascriptInterface
    public void btPrint2(final String address, final String imgsJson, final int dots, final String mode) { btPrint3(address, imgsJson, dots, mode, -1); }

    /** tail = مسافة الورق الفاضية بعد الطباعة بالنقاط (-1 = الافتراضي القديم) */
    @JavascriptInterface
    public void btPrint3(final String address, final String imgsJson, final int dots, final String mode, final int tail) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                String err = null;
                BluetoothSocket sock = null;
                try {
                    if (!hasBtPerm()) throw new Exception("صلاحية البلوتوث مش مفعّلة");
                    BluetoothAdapter ad = BluetoothAdapter.getDefaultAdapter();
                    if (ad == null || !ad.isEnabled()) throw new Exception("شغّل البلوتوث الأول");
                    sock = openSock(ad.getRemoteDevice(address));
                    OutputStream os = sock.getOutputStream();
                    boolean esc = !("cpcl".equals(mode) || "tspl".equals(mode));
                    if (esc) { os.write(new byte[]{0x1B, 0x40}); Thread.sleep(150); }
                    JSONArray arr = new JSONArray(imgsJson);
                    long total = 0;
                    for (int i = 0; i < arr.length(); i++) {
                        byte[] png = Base64.decode(arr.getString(i), Base64.DEFAULT);
                        Bitmap bmp = BitmapFactory.decodeByteArray(png, 0, png.length);
                        if (bmp == null) throw new Exception("الصورة مش سليمة");
                        if (bmp.getWidth() != dots) {
                            int h = Math.max(1, Math.round(bmp.getHeight() * (dots / (float) bmp.getWidth())));
                            bmp = Bitmap.createScaledBitmap(bmp, dots, h, true);
                        }
                        total += (long) ((bmp.getWidth() + 7) / 8) * bmp.getHeight();
                        if ("escstar".equals(mode)) rasterStar(os, bmp);
                        else if ("cpcl".equals(mode)) rasterCpcl(os, bmp, tail);
                        else if ("tspl".equals(mode)) rasterTspl(os, bmp, tail);
                        else raster(os, bmp);
                        if (esc) {
                            if (tail >= 0) os.write(new byte[]{0x1B, 0x4A, (byte) Math.min(255, tail)});
                            else os.write(new byte[]{0x1B, 0x64, 4});
                            os.write(new byte[]{0x1D, 0x56, 0x42, 0x00});
                        }
                        os.flush();
                        Thread.sleep(300);
                    }
                    Thread.sleep(Math.max(2000, total / 3));
                } catch (Exception e) {
                    err = e.getMessage() == null ? e.toString() : e.getMessage();
                } finally {
                    try { if (sock != null) sock.close(); } catch (Exception ignore) {}
                }
                done(err);
            }
        }).start();
    }

    private byte[] bits(Bitmap bmp, int y0, int rows, boolean invert) {
        int w = bmp.getWidth(), wb = (w + 7) / 8;
        int[] px = new int[w];
        byte[] data = new byte[wb * rows];
        for (int r = 0; r < rows; r++) {
            bmp.getPixels(px, 0, w, 0, y0 + r, w, 1);
            for (int x = 0; x < w; x++) {
                int c = px[x];
                int a = (c >>> 24) & 0xFF;
                int lum = (((c >> 16) & 0xFF) * 30 + ((c >> 8) & 0xFF) * 59 + (c & 0xFF) * 11) / 100;
                if (a > 0 && lum < 165) data[r * wb + (x >> 3)] |= (byte) (0x80 >> (x & 7));
            }
        }
        if (invert) for (int i = 0; i < data.length; i++) data[i] = (byte) ~data[i];
        return data;
    }

    /** ESC/POS الحديث: GS v 0 */
    private void raster(OutputStream os, Bitmap bmp) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight(), wb = (w + 7) / 8;
        int chunk = 64;
        for (int y0 = 0; y0 < h; y0 += chunk) {
            int rows = Math.min(chunk, h - y0);
            os.write(new byte[]{0x1D, 0x76, 0x30, 0x00, (byte) (wb & 0xFF), (byte) (wb >> 8), (byte) (rows & 0xFF), (byte) (rows >> 8)});
            os.write(bits(bmp, y0, rows, false));
            os.flush();
            Thread.sleep(60);
        }
    }

    /** ESC/POS القديم: ESC * 33 (24 نقطة) — للطابعات اللي مش بتفهم GS v 0 */
    private void rasterStar(OutputStream os, Bitmap bmp) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight();
        int[] px = new int[w];
        os.write(new byte[]{0x1B, 0x33, 24});
        for (int y0 = 0; y0 < h; y0 += 24) {
            byte[] col = new byte[w * 3];
            for (int r = 0; r < 24; r++) {
                int y = y0 + r;
                if (y >= h) break;
                bmp.getPixels(px, 0, w, 0, y, w, 1);
                for (int x = 0; x < w; x++) {
                    int c = px[x];
                    int a = (c >>> 24) & 0xFF;
                    int lum = (((c >> 16) & 0xFF) * 30 + ((c >> 8) & 0xFF) * 59 + (c & 0xFF) * 11) / 100;
                    if (a > 0 && lum < 165) col[x * 3 + (r >> 3)] |= (byte) (0x80 >> (r & 7));
                }
            }
            os.write(new byte[]{0x1B, 0x2A, 33, (byte) (w & 0xFF), (byte) (w >> 8)});
            os.write(col);
            os.write(0x0A);
            os.flush();
            Thread.sleep(60);
        }
        os.write(new byte[]{0x1B, 0x32});
    }

    /** CPCL (طابعات الشحن/الجيب زي Zebra وبعض الصيني) */
    private void rasterCpcl(OutputStream os, Bitmap bmp, int tail) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight(), wb = (w + 7) / 8;
        os.write(("! 0 200 200 " + (h + (tail >= 0 ? tail : 40)) + " 1\\r\\nPAGE-WIDTH " + w + "\\r\\nCG " + wb + " " + h + " 0 0 ").getBytes("US-ASCII"));
        int chunk = 64;
        for (int y0 = 0; y0 < h; y0 += chunk) {
            int rows = Math.min(chunk, h - y0);
            os.write(bits(bmp, y0, rows, false));
            os.flush();
            Thread.sleep(60);
        }
        os.write("\\r\\nFORM\\r\\nPRINT\\r\\n".getBytes("US-ASCII"));
    }

    /** TSPL (طابعات الليبل والباركود زي TSC/Xprinter/Gprinter) */
    private void rasterTspl(OutputStream os, Bitmap bmp, int tail) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight(), wb = (w + 7) / 8;
        int wmm = Math.round(w / 8f), hmm = Math.round(h / 8f) + (tail >= 0 ? Math.round(tail / 8f) : 2);
        os.write(("SIZE " + wmm + " mm," + hmm + " mm\\r\\nGAP 0 mm,0 mm\\r\\nDIRECTION 0\\r\\nCLS\\r\\nBITMAP 0,0," + wb + "," + h + ",0,").getBytes("US-ASCII"));
        int chunk = 64;
        for (int y0 = 0; y0 < h; y0 += chunk) {
            int rows = Math.min(chunk, h - y0);
            os.write(bits(bmp, y0, rows, true));
            os.flush();
            Thread.sleep(60);
        }
        os.write("\\r\\nPRINT 1,1\\r\\n".getBytes("US-ASCII"));
    }
    /* ===== حفظ ومشاركة الملفات ===== */
    private void fileDone(final boolean ok, final String msg) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                webView.evaluateJavascript("window.__fileDone&&window.__fileDone(" + ok + "," + JSONObject.quote(msg == null ? "" : msg) + ")", null);
            }
        });
    }

    @JavascriptInterface
    public void saveFile(final String name, final String mime, final String b64) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    if (Build.VERSION.SDK_INT < 29) throw new Exception("حفظ الملفات محتاج أندرويد 10 أو أحدث");
                    byte[] data = Base64.decode(b64, Base64.DEFAULT);
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                    v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
                    v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Mizanik");
                    Uri uri = activity.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    if (uri == null) throw new Exception("تعذر إنشاء الملف");
                    OutputStream o = activity.getContentResolver().openOutputStream(uri);
                    o.write(data);
                    o.close();
                    fileDone(true, uri.toString());
                } catch (Exception e) {
                    fileDone(false, e.getMessage() == null ? e.toString() : e.getMessage());
                }
            }
        }).start();
    }

    @JavascriptInterface
    public void shareFile(final String uri, final String mime) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(Intent.ACTION_SEND);
                    i.setType(mime);
                    i.putExtra(Intent.EXTRA_STREAM, Uri.parse(uri));
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    activity.startActivity(Intent.createChooser(i, "مشاركة"));
                } catch (Exception ignore) {}
            }
        });
    }

    @JavascriptInterface
    public void openFile(final String uri, final String mime) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(Intent.ACTION_VIEW);
                    i.setDataAndType(Uri.parse(uri), mime);
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    activity.startActivity(i);
                } catch (Exception e) {
                    fileDone(false, "مفيش تطبيق يفتح الملف ده");
                }
            }
        });
    }

    /* ===== الإشعارات ===== */
    @JavascriptInterface
    public void pushEnable(final boolean on) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(activity, KeepService.class);
                    if (on) {
                        if (Build.VERSION.SDK_INT >= 33 && activity.checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                            activity.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 7002);
                        }
                        if (Build.VERSION.SDK_INT >= 26) activity.startForegroundService(i); else activity.startService(i);
                    } else {
                        activity.stopService(i);
                    }
                } catch (Exception ignore) {}
            }
        });
    }

    @JavascriptInterface
    public void notify(final String title, final String body) {
        try {
            KeepService.alert(activity.getApplicationContext(), title, body);
        } catch (Exception ignore) {}
    }

    @JavascriptInterface
    public void batteryOpt() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS);
                    i.setData(Uri.parse("package:" + activity.getPackageName()));
                    activity.startActivity(i);
                } catch (Exception e) {
                    try { activity.startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)); } catch (Exception ignore) {}
                }
            }
        });
    }

    /* ===== ميزان عبر كابل USB (RS232 → USB / OTG) ===== */
    private UsbSerialPort usbPort;
    private volatile boolean usbRun = false;
    private static final String USB_PERM = "com.mizanik.USB_PERMISSION";

    private void usbState(final boolean ok, final String msg) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                webView.evaluateJavascript("window.__usbState&&window.__usbState(" + ok + "," + JSONObject.quote(msg == null ? "" : msg) + ")", null);
            }
        });
    }

    @JavascriptInterface
    public void usbOpen(final int baud) {
        try {
            final UsbManager m = (UsbManager) activity.getSystemService(Context.USB_SERVICE);
            List<UsbSerialDriver> ds = UsbSerialProber.getDefaultProber().findAllDrivers(m);
            if (ds.isEmpty()) { usbState(false, "مفيش جهاز USB متوصل. وصّل كابل الميزان (OTG) وجرّب تاني"); return; }
            final UsbSerialDriver drv = ds.get(0);
            if (!m.hasPermission(drv.getDevice())) {
                BroadcastReceiver r = new BroadcastReceiver() {
                    @Override
                    public void onReceive(Context c, Intent i) {
                        try { activity.unregisterReceiver(this); } catch (Exception ignore) {}
                        if (i.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)) usbStart(drv, baud);
                        else usbState(false, "لازم توافق على صلاحية USB");
                    }
                };
                IntentFilter f = new IntentFilter(USB_PERM);
                if (Build.VERSION.SDK_INT >= 33) activity.registerReceiver(r, f, Context.RECEIVER_NOT_EXPORTED);
                else activity.registerReceiver(r, f);
                int fl = Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0;
                Intent pi = new Intent(USB_PERM);
                pi.setPackage(activity.getPackageName());
                m.requestPermission(drv.getDevice(), PendingIntent.getBroadcast(activity, 0, pi, fl));
                return;
            }
            usbStart(drv, baud);
        } catch (Exception e) {
            usbState(false, e.getMessage() == null ? e.toString() : e.getMessage());
        }
    }

    private void usbStart(UsbSerialDriver drv, int baud) {
        try {
            usbClose();
            UsbManager m = (UsbManager) activity.getSystemService(Context.USB_SERVICE);
            UsbDeviceConnection c = m.openDevice(drv.getDevice());
            if (c == null) { usbState(false, "تعذر فتح جهاز USB"); return; }
            final UsbSerialPort p = drv.getPorts().get(0);
            p.open(c);
            p.setParameters(baud > 0 ? baud : 9600, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE);
            usbPort = p;
            usbRun = true;
            usbState(true, "");
            new Thread(new Runnable() {
                @Override
                public void run() {
                    byte[] buf = new byte[1024];
                    try {
                        while (usbRun) {
                            int n = p.read(buf, 500);
                            if (n > 0) {
                                final String s = new String(buf, 0, n, "ISO-8859-1");
                                activity.runOnUiThread(new Runnable() {
                                    @Override
                                    public void run() {
                                        webView.evaluateJavascript("window.__usbData&&window.__usbData(" + JSONObject.quote(s) + ")", null);
                                    }
                                });
                            }
                        }
                    } catch (Exception e) {
                        if (usbRun) { usbRun = false; usbState(false, "اتقطع الاتصال بالميزان"); }
                    }
                }
            }).start();
        } catch (Exception e) {
            usbState(false, e.getMessage() == null ? e.toString() : e.getMessage());
        }
    }

    @JavascriptInterface
    public void usbClose() {
        usbRun = false;
        try { if (usbPort != null) usbPort.close(); } catch (Exception ignore) {}
        usbPort = null;
    }
}
''' % pkg).replace('__BUILD__', os.environ.get('GITHUB_RUN_NUMBER','0')))
open(os.path.join(d,'KeepService.java'),'w',encoding='utf-8').write('''package %s;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import androidx.core.app.NotificationCompat;

public class KeepService extends Service {
    static void channels(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel("mz_keep", "تشغيل في الخلفية", NotificationManager.IMPORTANCE_MIN));
        NotificationChannel a = new NotificationChannel("mz_alerts", "تنبيهات الإدارة", NotificationManager.IMPORTANCE_HIGH);
        nm.createNotificationChannel(a);
    }

    static PendingIntent open(Context c) {
        Intent i = c.getPackageManager().getLaunchIntentForPackage(c.getPackageName());
        if (i != null) i.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        int fl = Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0;
        return PendingIntent.getActivity(c, 0, i, fl);
    }

    static void alert(Context c, String title, String body) {
        channels(c);
        Notification n = new NotificationCompat.Builder(c, "mz_alerts")
                .setSmallIcon(c.getApplicationInfo().icon)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setAutoCancel(true)
                .setContentIntent(open(c))
                .build();
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), n);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        channels(this);
        Notification n = new NotificationCompat.Builder(this, "mz_keep")
                .setSmallIcon(getApplicationInfo().icon)
                .setContentTitle("ميزانك شغال")
                .setContentText("بيستقبل تنبيهات الإدارة")
                .setPriority(NotificationCompat.PRIORITY_MIN)
                .setOngoing(true)
                .setContentIntent(open(this))
                .build();
        if (Build.VERSION.SDK_INT >= 29) startForeground(4101, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        else startForeground(4101, n);
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
''' % pkg)

# --- manifest: صلاحيات الإشعارات والملفات وUSB + الخدمة ---
s=open(man,encoding='utf-8').read()
for perm in ['android.permission.POST_NOTIFICATIONS','android.permission.FOREGROUND_SERVICE','android.permission.FOREGROUND_SERVICE_DATA_SYNC','android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS']:
    if perm not in s:
        s=s.replace('<application','<uses-permission android:name="%s" />\n    <application'%perm,1)
if 'android.hardware.usb.host' not in s:
    s=s.replace('<application','<uses-feature android:name="android.hardware.usb.host" android:required="false" />\n    <application',1)
if 'KeepService' not in s:
    s=s.replace('</application>','<service android:name="%s.KeepService" android:exported="false" android:foregroundServiceType="dataSync" />\n    </application>'%pkg,1)
open(man,'w',encoding='utf-8').write(s)

# --- gradle: مكتبة USB serial من JitPack ---
rg='android/build.gradle'
g=open(rg,encoding='utf-8').read()
if 'jitpack.io' not in g:
    g=g.replace('mavenCentral()',"mavenCentral()\n        maven { url 'https://jitpack.io' }")
    open(rg,'w',encoding='utf-8').write(g)
if os.path.exists('android/settings.gradle'):
    st=open('android/settings.gradle',encoding='utf-8').read()
    if 'dependencyResolutionManagement' in st and 'jitpack.io' not in st:
        st=st.replace('mavenCentral()',"mavenCentral()\n        maven { url 'https://jitpack.io' }")
        open('android/settings.gradle','w',encoding='utf-8').write(st)
ag='android/app/build.gradle'
a=open(ag,encoding='utf-8').read()
if 'usb-serial-for-android' not in a:
    a=a.replace('dependencies {',"dependencies {\n    implementation 'com.github.mik3y:usb-serial-for-android:3.8.1'",1)
    open(ag,'w',encoding='utf-8').write(a)

# --- MainActivity: خلّي مؤقتات الموقع شغالة والتطبيق في الخلفية (للإشعارات) ---
m=open(main,encoding='utf-8').read()
if 'resumeTimers' not in m:
    m=m.replace('public class MainActivity extends BridgeActivity {','public class MainActivity extends BridgeActivity {\n    @Override\n    public void onPause() {\n        super.onPause();\n        try { if (this.bridge != null && this.bridge.getWebView() != null) this.bridge.getWebView().resumeTimers(); } catch (Exception e) {}\n    }\n',1)
    open(main,'w',encoding='utf-8').write(m)
print('patched',main,pkg)
