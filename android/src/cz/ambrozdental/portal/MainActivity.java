package cz.ambrozdental.portal;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Intent;
import android.content.ServiceConnection;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.Binder;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Parcel;
import android.os.RemoteException;
import android.view.Gravity;
import android.widget.TextView;
import android.widget.Toast;

/** The installed browser owns authentication, Web Push and downloads. */
public final class MainActivity extends Activity {
    private static final Uri HOME = Uri.parse("https://ambroz-portal.vercel.app/");
    private static final String SERVICE = "android.support.customtabs.action.CustomTabsService";
    private static final String API = "android.support.customtabs.ICustomTabsService";
    private static final String CALLBACK = "android.support.customtabs.ICustomTabsCallback";
    private final Handler main = new Handler(Looper.getMainLooper());
    private BrowserConnection connection;
    private boolean launched;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        launched = state != null && state.getBoolean("launched");
        TextView loading = new TextView(this);
        loading.setGravity(Gravity.CENTER);
        loading.setTextColor(0xff806033);
        loading.setTextSize(18);
        loading.setText("Otevírám portál kliniky…");
        setContentView(loading);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("launched", launched);
        super.onSaveInstanceState(state);
    }

    private Intent portal() {
        // Never forward incoming intents, extras, flags or URLs.
        return new Intent(Intent.ACTION_VIEW, HOME).addCategory(Intent.CATEGORY_BROWSABLE);
    }

    @Override protected void onResume() {
        super.onResume();
        if (launched) { finish(); return; } // Back from the portal.
        PackageManager pm = getPackageManager();
        ResolveInfo preferred = pm.resolveActivity(portal().setData(Uri.parse("https://")),
                PackageManager.MATCH_DEFAULT_ONLY);
        String browser = preferred == null ? null : preferred.activityInfo.packageName;
        if (browser == null || pm.resolveService(new Intent(SERVICE).setPackage(browser), 0) == null)
            browser = "com.android.chrome";
        BrowserConnection c = new BrowserConnection(browser);
        connection = c;
        try {
            if (bindService(new Intent(SERVICE).setPackage(browser), c, BIND_AUTO_CREATE)) {
                main.postDelayed(c.timeout, 3500);
                return;
            }
        } catch (SecurityException ignored) { }
        fallback();
    }

    private boolean launch(Intent intent) {
        try {
            launched = true;
            startActivity(intent);
            return true;
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            launched = false;
            return false;
        }
    }

    private void fallback() {
        release();
        if (!launch(portal())) {
            Toast.makeText(this, "Pro otevření portálu potřebujete webový prohlížeč.",
                    Toast.LENGTH_LONG).show();
            finish();
        }
    }

    private void release() {
        BrowserConnection c = connection;
        connection = null;
        if (c == null) return;
        main.removeCallbacks(c.timeout);
        try { unbindService(c); } catch (IllegalArgumentException alreadyDetached) { }
    }

    @Override protected void onPause() {
        if (!launched) release(); // Do not open a browser after the user leaves.
        super.onPause();
    }

    @Override protected void onDestroy() {
        release();
        super.onDestroy();
    }

    private final class BrowserConnection implements ServiceConnection {
        final String browser;
        final IBinder session = new Session();
        final Runnable timeout = () -> complete(false);

        BrowserConnection(String browser) { this.browser = browser; }

        @Override public void onServiceConnected(ComponentName name, IBinder service) {
            if (connection != this || launched) return;
            new Thread(() -> {
                boolean ready = register(service, session);
                main.post(() -> complete(ready));
            }, "PortalSession").start();
        }

        @Override public void onServiceDisconnected(ComponentName name) { complete(false); }

        private void complete(boolean ready) {
            if (connection != this || launched || isFinishing()) return;
            main.removeCallbacks(timeout);
            if (ready) {
                Bundle extras = new Bundle();
                extras.putBinder("android.support.customtabs.extra.SESSION", session);
                extras.putBoolean("android.support.customtabs.extra.LAUNCH_AS_TRUSTED_WEB_ACTIVITY", true);
                // The browser validates the signing certificate against the site's Digital Asset Links.
                if (launch(portal().setPackage(browser).putExtras(extras))) return;
            }
            fallback();
        }
    }

    // Wire format of the public, version-stable Custom Tabs AIDL newSession method (ID 2).
    private static boolean register(IBinder service, IBinder callback) {
        Parcel data = Parcel.obtain(), reply = Parcel.obtain();
        try {
            data.writeInterfaceToken(API);
            data.writeStrongBinder(callback);
            if (!service.transact(IBinder.FIRST_CALL_TRANSACTION + 2, data, reply, 0)) return false;
            reply.readException();
            return reply.readInt() != 0;
        } catch (RemoteException | RuntimeException unavailable) {
            return false;
        } finally {
            reply.recycle();
            data.recycle();
        }
    }

    // The browser needs a live session token. No page or navigation data is collected.
    private static final class Session extends Binder {
        Session() { attachInterface(null, CALLBACK); }

        @Override protected boolean onTransact(int code, Parcel data, Parcel reply, int flags)
                throws RemoteException {
            if (code < FIRST_CALL_TRANSACTION || code > LAST_CALL_TRANSACTION)
                return super.onTransact(code, data, reply, flags);
            data.enforceInterface(CALLBACK);
            if (reply != null && (flags & FLAG_ONEWAY) == 0) {
                reply.writeNoException();
                reply.writeInt(0); // No result bundle for extraCallbackWithResult.
            }
            return true;
        }
    }
}
