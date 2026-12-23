package vn.edu.vnu.registration.domain.auth;

import vn.edu.vnu.registration.domain.port.PasswordVerifier;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.LongSupplier;

/**
 * Nhớ các lần kiểm tra mật khẩu ĐÚNG trong một thời gian ngắn để không phải băm BCrypt lại.
 *
 * <p>BCrypt là hàm thuần: cùng (mật khẩu, hash) luôn cho cùng kết quả. Khi một sinh viên đăng nhập lại
 * nhiều lần (token hết hạn, bấm lại khi hệ thống chậm, mở nhiều tab), mỗi lần tốn khoảng 50–100 ms CPU.
 * Lớp này giữ khóa {@code HMAC-SHA256(khóa ngẫu nhiên, hash || mật khẩu)} của lần kiểm tra đúng trong
 * {@code ttl}; lần sau cùng cặp đó trả {@code true} ngay.
 *
 * <ul>
 *   <li>Chỉ nhớ kết quả đúng. Mật khẩu sai luôn đi qua BCrypt, nên dò mật khẩu không nhanh hơn.</li>
 *   <li>Không giữ mật khẩu hay hash dạng rõ: khóa HMAC sinh ngẫu nhiên mỗi lần khởi động, chỉ nằm trong RAM.</li>
 *   <li>Hash nằm trong khóa, nên đổi mật khẩu (hash mới) làm mục cũ không còn khớp.</li>
 *   <li>{@code ttlMillis <= 0} là tắt: trả lại nguyên {@code delegate}.</li>
 * </ul>
 */
public final class CachingPasswordVerifier implements PasswordVerifier {
    private final PasswordVerifier delegate;
    private final long ttlNanos;
    private final int maxEntries;
    private final LongSupplier nanoTicker;
    private final byte[] key;
    private final ConcurrentHashMap<String, Long> verified = new ConcurrentHashMap<>();

    CachingPasswordVerifier(PasswordVerifier delegate, long ttlMillis, int maxEntries, LongSupplier nanoTicker) {
        this.delegate = delegate;
        this.ttlNanos = ttlMillis * 1_000_000L;
        this.maxEntries = maxEntries;
        this.nanoTicker = nanoTicker;
        this.key = new byte[32];
        new SecureRandom().nextBytes(key);
    }

    public static PasswordVerifier wrap(PasswordVerifier delegate, long ttlMillis, int maxEntries) {
        return wrap(delegate, ttlMillis, maxEntries, System::nanoTime);
    }

    static PasswordVerifier wrap(PasswordVerifier delegate, long ttlMillis, int maxEntries, LongSupplier nanoTicker) {
        return ttlMillis <= 0 ? delegate : new CachingPasswordVerifier(delegate, ttlMillis, maxEntries, nanoTicker);
    }

    @Override
    public boolean matches(String raw, String hash) {
        if (raw == null || hash == null) return delegate.matches(raw, hash);
        var k = fingerprint(raw, hash);
        long now = nanoTicker.getAsLong();
        Long expiresAt = verified.get(k);
        if (expiresAt != null) {
            if (expiresAt - now > 0) return true;
            verified.remove(k, expiresAt);
        }
        boolean ok = delegate.matches(raw, hash);
        if (ok) {
            // Đầy thì xóa hết: đơn giản, giới hạn bộ nhớ; lần sau chỉ tốn lại một lượt BCrypt mỗi tài khoản.
            if (verified.size() >= maxEntries) verified.clear();
            verified.put(k, now + ttlNanos);
        }
        return ok;
    }

    private String fingerprint(String raw, String hash) {
        try {
            var mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            mac.update(hash.getBytes(StandardCharsets.UTF_8));
            mac.update((byte) 0);
            return Base64.getEncoder().encodeToString(mac.doFinal(raw.getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException(e);
        }
    }
}
