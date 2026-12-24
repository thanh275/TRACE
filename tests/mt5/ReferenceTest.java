// Offline adapter check. Compile only with the matching, separately obtained JForex API.
import com.dukascopy.api.*;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.nio.file.*;
import java.util.*;

public final class ReferenceTest {
    static final long HOUR=3600000L, TIME=1735732800000L;
    static long now=TIME+2*HOUR+1000L;
    static boolean stopped;
    static int calls;

    private static <T> T fake(Class<T> type, InvocationHandler handler) {
        return type.cast(Proxy.newProxyInstance(type.getClassLoader(),new Class<?>[]{type},handler));
    }

    private static Object answer(Object obj, java.lang.reflect.Method method,Object[] args) {
        switch(method.getName()) {
            case "getTime": return now;
            case "getTimeOfFirstTick": return TIME;
            case "stop": stopped=true; return null;
            case "isStopped": return stopped;
            case "getSubscribedInstruments": return Collections.singleton(Instrument.XAUUSD);
            case "getHistory": return fake(IHistory.class,ReferenceTest::answer);
            case "getConsole": return fake(IConsole.class,ReferenceTest::answer);
            case "getOut": return System.out;
            case "getErr": return System.err;
            case "getDataService": return fake(IDataService.class,ReferenceTest::answer);
            case "getFXSentimentIndex": return fake(IFXSentimentIndex.class,ReferenceTest::answer);
            case "getIndexTime": return TIME+2*HOUR;
            case "getIndexValue": return 52.5;
            case "getTicks":
                long t=(Long)args[1];
                if (args[0]!=Instrument.XAUUSD || (Long)args[2]!=t+899999L) throw new AssertionError();
                calls++;
                return Arrays.asList(quote(t),quote(t),quote(t+899999));
            case "getId": return "event-id";
            case "getCountry": return "US";
            case "getCurrencies": return Collections.singleton("USD");
            case "getEventDate": return now+HOUR;
            case "getPublishDate": return now-2000;
            case "getHeader": return "USD · Giá tiêu dùng";
            case "getDetails": return Collections.emptyList();
            case "getCopyright": return "Local fixture";
            default: throw new AssertionError(method.getName());
        }
    }

    static ITick quote(long at) {
        return fake(ITick.class,(o,m,a)->{
            switch(m.getName()) {
                case "getTime": return at;
                case "getBid": return 2520.;
                case "getAsk": return 2520.02;
                case "getBidVolume": return 3.;
                case "getAskVolume": return 1.5;
                default: throw new AssertionError(m.getName());
            }
        });
    }

    public static void main(String[] args) throws Exception {
        Path root=Paths.get(args[0]);
        if (Files.exists(root.resolve("TraceXAU"))) throw new AssertionError();
        IContext api=fake(IContext.class,(o,m,a)->{
            if (m.getName().equals("getFilesDir")) return root.toFile();
            return answer(o,m,a);
        });
        new TraceReference().onStart(api);
        if (!stopped || calls!=0 || Files.exists(root.resolve("TraceXAU"))) throw new AssertionError();
        stopped=false;
        TraceReference exporter=new TraceReference();
        exporter.allowed=true;
        exporter.onStart(api);
        exporter.onMessage(fake(INewsMessage.class,ReferenceTest::answer));
        if (stopped || calls!=4 || Files.exists(root.resolve("TraceXAU/events.tsv"))) throw new AssertionError();
        exporter.headlines=true;
        exporter.onMessage(fake(INewsMessage.class,ReferenceTest::answer));
        exporter.onMessage(fake(ICalendarMessage.class,ReferenceTest::answer));
        now+=11000;
        exporter.onTick(Instrument.XAUUSD,quote(now));
        exporter.onStop();
        if (stopped || calls!=8) throw new AssertionError();
        TraceReference resumed=new TraceReference();
        resumed.allowed=true;
        resumed.onStart(api);
        resumed.onStop();
        if (stopped || calls!=8) throw new AssertionError();
        System.out.println("Local JForex mock export and resume OK");
    }
}
