package vn.edu.vnu.registration.api;

public interface RateLimiter {
    void ip(String ip);
    void account(long id);
    void login(String code);
}
