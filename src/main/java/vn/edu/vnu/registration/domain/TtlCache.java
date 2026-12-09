package vn.edu.vnu.registration.domain;

import java.util.concurrent.ConcurrentHashMap;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/**
 * Cache trong bộ nhớ có thời hạn, dùng cho các endpoint chỉ đọc (GET /sections, GET /registration).
 *
 * <ul>
 *   <li>Single-flight: khi một khóa hết hạn, chỉ một luồng gọi {@code loader}; các luồng khác cùng khóa chờ và dùng kết quả đó.</li>
 *   <li>Giới hạn số khóa: vượt {@code maxEntries} thì xóa toàn bộ, tránh tham số tìm kiếm tự do làm phình bộ nhớ.</li>
 *   <li>Lỗi từ {@code loader} không được cache.</li>
 *   <li>{@code ttlMillis <= 0} tắt cache: mọi lần gọi đều chạy {@code loader}.</li>
 * </ul>
 *
 * Dữ liệu trong cache chỉ để hiển thị; không dùng để quyết định đăng ký.
 */
public final class TtlCache<K, V> {
    private final long ttlNanos;
    private final int maxEntries;
    private final LongSupplier nanoTicker;
    private final ConcurrentHashMap<K, Slot<V>> slots = new ConcurrentHashMap<>();

    private static final class Slot<V> {
        private V value;
        private long expiresAt;
        private boolean loaded;
    }

    public TtlCache(long ttlMillis, int maxEntries) {
        this(ttlMillis, maxEntries, System::nanoTime);
    }

    public TtlCache(long ttlMillis, int maxEntries, LongSupplier nanoTicker) {
        if (maxEntries < 1) throw new IllegalArgumentException("maxEntries phải >= 1");
        this.ttlNanos = Math.max(0, ttlMillis) * 1_000_000L;
        this.maxEntries = maxEntries;
        this.nanoTicker = nanoTicker;
    }

    public static <K, V> TtlCache<K, V> disabled() {
        return new TtlCache<>(0, 1);
    }

    public boolean enabled() {
        return ttlNanos > 0;
    }

    public V get(K key, Supplier<V> loader) {
        if (!enabled()) return loader.get();
        if (slots.size() >= maxEntries && !slots.containsKey(key)) slots.clear();
        Slot<V> slot = slots.computeIfAbsent(key, k -> new Slot<>());
        synchronized (slot) {
            long now = nanoTicker.getAsLong();
            if (slot.loaded && now - slot.expiresAt < 0) return slot.value;
            V value = loader.get();
            slot.value = value;
            slot.expiresAt = now + ttlNanos;
            slot.loaded = true;
            return value;
        }
    }

    /** Xóa toàn bộ; gọi sau khi admin sửa dữ liệu để thay đổi hiện ra ngay. */
    public void invalidateAll() {
        slots.clear();
    }

    int size() {
        return slots.size();
    }
}
