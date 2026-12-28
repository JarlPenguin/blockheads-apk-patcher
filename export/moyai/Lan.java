package moyai;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;

/** Announces a world on the local network and finds the others'. patches/lan.c is the game's side of it. */
public final class Lan {
    private static final String TYPE = "_blockheads_1_7._tcp"; // the iPhone version's
    private static final List<String> found = new ArrayList<>();
    private static final ArrayDeque<NsdServiceInfo> waiting = new ArrayDeque<>();
    private static NsdManager.RegistrationListener published;
    private static NsdManager.DiscoveryListener searching;

    private static NsdManager nsd() { return (NsdManager) Screen.game.getApplicationContext().getSystemService(Context.NSD_SERVICE); }

    public static synchronized void publish(String name, int port) {
        unpublish();
        NsdServiceInfo i = new NsdServiceInfo();
        i.setServiceName(name.isEmpty() ? "The Blockheads" : name);
        i.setServiceType(TYPE);
        i.setPort(port);
        published = new NsdManager.RegistrationListener() {
            @Override public void onRegistrationFailed(NsdServiceInfo i, int e) { say("the world can't be announced", e); }
            @Override public void onUnregistrationFailed(NsdServiceInfo i, int e) {}
            @Override public void onServiceRegistered(NsdServiceInfo i) {}
            @Override public void onServiceUnregistered(NsdServiceInfo i) {}
        };
        nsd().registerService(i, NsdManager.PROTOCOL_DNS_SD, published);
    }

    public static synchronized void unpublish() {
        if (published != null) nsd().unregisterService(published);
        published = null;
    }

    public static synchronized void search() {
        stop();
        found.clear();
        searching = new NsdManager.DiscoveryListener() {
            @Override public void onStartDiscoveryFailed(String t, int e) { say("can't search for worlds", e); }
            @Override public void onStopDiscoveryFailed(String t, int e) {}
            @Override public void onDiscoveryStarted(String t) {}
            @Override public void onDiscoveryStopped(String t) {}
            @Override public void onServiceLost(NsdServiceInfo i) {}
            @Override public void onServiceFound(NsdServiceInfo i) {
                synchronized (Lan.class) {
                    waiting.add(i);
                    if (waiting.size() == 1) resolve();
                }
            }
        };
        nsd().discoverServices(TYPE, NsdManager.PROTOCOL_DNS_SD, searching);
    }

    /** One at a time, older Androids refuse a second one. */
    private static void resolve() {
        nsd().resolveService(waiting.peek(), new NsdManager.ResolveListener() {
            @Override public void onResolveFailed(NsdServiceInfo i, int e) { next(null); }
            @Override public void onServiceResolved(NsdServiceInfo i) { next(i); }
        });
    }

    private static synchronized void next(NsdServiceInfo i) {
        // the game's connections are IPv4
        if (i != null && i.getHost() instanceof java.net.Inet4Address) {
            String host = i.getHost().getHostAddress(), port = String.valueOf(i.getPort());
            boolean had = false;
            for (int k = 0; k < found.size(); k += 3) had |= found.get(k).equals(host) && found.get(k + 1).equals(port);
            if (!had) {
                found.add(host);
                found.add(port);
                found.add(i.getServiceName());
            }
        }
        waiting.poll();
        if (!waiting.isEmpty()) resolve();
    }

    public static synchronized String[] found() { return found.toArray(new String[0]); }

    public static synchronized void stop() {
        if (searching != null) nsd().stopServiceDiscovery(searching);
        searching = null;
    }

    private static void say(String what, int error) { android.util.Log.e("LAN", what + ": " + error); }
}
