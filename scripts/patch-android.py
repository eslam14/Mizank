# يعدّل مشروع الأندرويد بعد cap add: صلاحيات الكاميرا + جسر الطباعة (window.print) + اسم التطبيق
import re,glob,os
man='android/app/src/main/AndroidManifest.xml'
s=open(man,encoding='utf-8').read()
for perm in ['android.permission.CAMERA','android.permission.INTERNET','android.permission.ACCESS_NETWORK_STATE']:
    if perm not in s:
        s=s.replace('<application','<uses-permission android:name="%s" />\n    <application'%perm,1)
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
open(os.path.join(d,'PrintBridge.java'),'w',encoding='utf-8').write('''package %s;

import android.app.Activity;
import android.content.Context;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

public class PrintBridge {
    private final Activity activity;
    private final WebView webView;
    public PrintBridge(Activity a, WebView w) { activity = a; webView = w; }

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
}
''' % pkg)
print('patched',main,pkg)
