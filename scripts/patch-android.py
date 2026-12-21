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
import android.content.Context;
import android.content.pm.PackageManager;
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
    public void btPrint2(final String address, final String imgsJson, final int dots, final String mode) {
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
                        else if ("cpcl".equals(mode)) rasterCpcl(os, bmp);
                        else if ("tspl".equals(mode)) rasterTspl(os, bmp);
                        else raster(os, bmp);
                        if (esc) {
                            os.write(new byte[]{0x1B, 0x64, 4});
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
    private void rasterCpcl(OutputStream os, Bitmap bmp) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight(), wb = (w + 7) / 8;
        os.write(("! 0 200 200 " + (h + 40) + " 1\\r\\nPAGE-WIDTH " + w + "\\r\\nCG " + wb + " " + h + " 0 0 ").getBytes("US-ASCII"));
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
    private void rasterTspl(OutputStream os, Bitmap bmp) throws Exception {
        int w = bmp.getWidth(), h = bmp.getHeight(), wb = (w + 7) / 8;
        int wmm = Math.round(w / 8f), hmm = Math.round(h / 8f) + 2;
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
}
''' % pkg).replace('__BUILD__', os.environ.get('GITHUB_RUN_NUMBER','0')))
print('patched',main,pkg)
