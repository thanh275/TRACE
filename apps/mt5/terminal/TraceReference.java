// Optional JForex strategy. Use only with permission to retain local research data.
// No credentials, account details, order management, network clients or FullAccess.
import com.dukascopy.api.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.GZIPOutputStream;

public class TraceReference implements IStrategy {
    @Configurable("I have permission to retain XAU/USD history and SWFX for private research")
    public boolean allowed = false;
    @Configurable("I also have permission to retain news headlines and USD calendar details")
    public boolean headlines = false;
    private static final long HOUR = 3600000L;
    private static final long MIN = 631152000000L;
    private static final long MAX_BYTES = 100000000000L;
    private static final Instrument GOLD = Instrument.XAUUSD;
    private final Set<Long> saved = new HashSet<>();
    private IContext api;
    private Path root;
    private long floor, cursor, latest, next, size;
    private boolean running;

    public void onStart(IContext context) {
        api = context;
        if (!allowed || !api.getSubscribedInstruments().contains(GOLD)) {
            api.getConsole().getErr().println("TRACE: enable XAU/USD in JForex and confirm data rights first.");
            api.stop();
            return;
        }
        try {
            root = api.getFilesDir().toPath().resolve("TraceXAU");
            Files.createDirectories(root);
            if (Files.isSymbolicLink(root)) throw new IOException();
            Path index = root.resolve("pages.tsv");
            if (Files.exists(index)) {
                if (Files.size(index)>16000000 || Files.isSymbolicLink(index)) throw new IOException();
                for (String line : Files.readAllLines(index, StandardCharsets.US_ASCII)) {
                    String[] entry = line.split("\t");
                    if (entry.length!=2) throw new IOException();
                    long hour=Long.parseLong(entry[0]);
                    if (hour<MIN || hour%HOUR!=0 || !saved.add(hour)) throw new IOException();
                    if (Files.size(file(hour))!=Long.parseLong(entry[1])) throw new IOException();
                }
            }
            try (DirectoryStream<Path> contents = Files.newDirectoryStream(root)) {
                for (Path p : contents) {
                    if (Files.isSymbolicLink(p) || !Files.isRegularFile(p)) throw new IOException();
                    size+=Files.size(p);
                }
            }
            long first = api.getDataService().getTimeOfFirstTick(GOLD);
            floor = first>=MIN ? first/HOUR*HOUR : 1420070400000L;
            cursor=api.getTime()/HOUR*HOUR-HOUR;
            latest=cursor;
            running=true;
            api.getConsole().getOut().println("TRACE: local reference folder "+root);
            step();
        } catch (Exception ex) {
            halt();
        }
    }

    private void halt() {
        running=false;
        api.getConsole().getErr().println("TRACE: paused. Check data rights, disk, history and local files.");
        api.stop();
    }

    private Path file(long hour) { return root.resolve(Long.toString(hour)+".xau.gz"); }

    private void append(String name,String line) throws IOException {
        byte[] bytes=(line+"\n").getBytes(StandardCharsets.US_ASCII);
        Path target=root.resolve(name);
        if (Files.isSymbolicLink(target) || bytes.length>12000 || size+bytes.length>MAX_BYTES) throw new IOException();
        Files.write(target,bytes,StandardOpenOption.CREATE,StandardOpenOption.APPEND,LinkOption.NOFOLLOW_LINKS);
        size+=bytes.length;
    }

    private void index(long hour) throws IOException {
        append("pages.tsv",hour+"\t"+Files.size(file(hour)));
        saved.add(hour);
    }

    private long lastSentiment, nextSentiment;

    private void sentiment(long now) throws IOException {
        if (now<nextSentiment) return;
        nextSentiment=now+60000;
        try {
            IFXSentimentIndex s=api.getDataService().getFXSentimentIndex(GOLD);
            if (s!=null && s.getIndexTime()>lastSentiment && s.getIndexTime()<=now &&
                    now-s.getIndexTime()<HOUR && s.getIndexValue()>=0 && s.getIndexValue()<=100) {
                lastSentiment=s.getIndexTime();
                append("swfx.tsv",now+"\t"+lastSentiment+"\t"+s.getIndexValue());
            }
        } catch (RuntimeException unavailable) {
            // Absence is explicit. Never infer gold positioning from another symbol.
        }
    }

    private void step() throws IOException, JFException {
        long seen=api.getTime();
        if (!running || seen<next || api.isStopped()) return;
        next=seen+10000;
        if (size+12000000>MAX_BYTES || root.toFile().getUsableSpace()<20000000000L) throw new IOException();
        sentiment(seen);
        long end=seen/HOUR*HOUR;
        while (latest<end && saved.contains(latest)) latest+=HOUR;
        while (cursor>=floor && saved.contains(cursor)) cursor-=HOUR;
        long start=latest<end ? latest : cursor;
        if (start<floor || start>=end) return;
        Path target=file(start);
        if (Files.isSymbolicLink(target)) throw new IOException();
        if (Files.exists(target)) { index(start); return; }
        List<ITick> ticks=new ArrayList<>();
        for (int i=0;i<4;i++) {
            long from=start+i*900000L;
            List<ITick> part=api.getHistory().getTicks(GOLD,from,from+899999L);
            if (part==null || ticks.size()+part.size()>300000) throw new IOException();
            ticks.addAll(part);
        }
        Path tmp=Files.createTempFile(root,"hour-",".part");
        try {
            try (DataOutputStream out=new DataOutputStream(new GZIPOutputStream(
                    new BufferedOutputStream(Files.newOutputStream(tmp))))) {
                out.writeBytes("TRCXAU01");
                out.writeLong(start);
                out.writeLong(seen);
                out.writeInt(ticks.size());
                long prev=start;
                for (ITick q : ticks) {
                    long t=q.getTime();
                    if (t<prev || t>=start+HOUR || !(q.getAsk()>=q.getBid() && q.getBid()>0)) throw new IOException();
                    out.writeInt((int)(t-start));
                    out.writeDouble(q.getBid());
                    out.writeDouble(q.getAsk());
                    out.writeFloat((float)q.getBidVolume());
                    out.writeFloat((float)q.getAskVolume());
                    prev=t;
                }
            }
            Files.move(tmp,target);
            size+=Files.size(target);
            index(start);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private String encode(String value) {
        if (value==null) return "";
        byte[] data=value.substring(0,Math.min(value.length(),360)).getBytes(StandardCharsets.UTF_8);
        return Base64.getEncoder().encodeToString(data);
    }

    public void onMessage(IMessage message) {
        if (!running || !headlines || !(message instanceof INewsMessage)) return;
        INewsMessage m=(INewsMessage)message;
        try {
            boolean calendar=m instanceof ICalendarMessage;
            long timestamp=m.getPublishDate();
            String info="";
            if (calendar) {
                ICalendarMessage c=(ICalendarMessage)m;
                if (!"US".equalsIgnoreCase(c.getCountry()) && !m.getCurrencies().contains("USD")) return;
                timestamp=c.getEventDate();
                if (c.getDetails()!=null && !c.getDetails().isEmpty()) {
                    ICalendarMessage.Detail d=c.getDetails().get(0);
                    info=d.getDescription()+" | "+d.getExpected()+" | "+d.getActual()+" | "+d.getPrevious();
                }
            } else if (!m.getCurrencies().contains("USD") && !m.getCurrencies().contains("XAU")) return;
            if (timestamp<MIN || m.getHeader()==null || m.getId()==null) return;
            append("events.tsv",(calendar?"USD":"news")+"\t"+api.getTime()+"\t"+timestamp+"\t"+
                   encode(m.getId())+"\t"+encode(m.getHeader())+"\t"+encode(info)+"\t"+encode(m.getCopyright()));
        } catch (Exception e) {
            headlines=false;
            api.getConsole().getErr().println("TRACE: optional news stream paused.");
        }
    }

    public void onTick(Instrument instrument,ITick tick) {
        if (instrument!=GOLD || !running) return;
        try { step(); } catch (JFException e) {
            next=api.getTime()+300000;
            api.getConsole().getErr().println("TRACE: history unavailable. Retry in five minutes.");
        } catch (Exception e) { halt(); }
    }
    public void onAccount(IAccount account) {}
    public void onBar(Instrument instrument,Period period,IBar ask,IBar bid) {}
    public void onStop() { running=false; }
}
