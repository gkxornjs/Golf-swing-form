package com.golfswing.common.security;

import java.io.IOException;
import java.net.InetAddress;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;

import org.springframework.http.MediaType;
import org.springframework.http.ProblemDetail;
import org.springframework.web.filter.OncePerRequestFilter;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.common.error.ProblemFactory;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

/**
 * Request checks for every /api/** request, in this order (openapi.yaml "요청 검사"):
 * 1. X-Origin-Verify must equal APP_ORIGIN_VERIFY_SECRET (skipped when the secret is empty; prod refuses to start then)
 *    -> 403 ORIGIN_NOT_VERIFIED
 * 2. X-API-Key must equal APP_API_KEY -> 401 UNAUTHORIZED
 * /actuator/** is allowed without headers but only from loopback (deploy health check).
 */
public class ApiKeyFilter extends OncePerRequestFilter {

    public static final String ORIGIN_HEADER = "X-Origin-Verify";
    public static final String API_KEY_HEADER = "X-API-Key";

    private final byte[] apiKey;
    private final byte[] originSecret;
    private final ProblemFactory problems;
    private final ObjectMapper objectMapper;

    public ApiKeyFilter(String apiKey, String originSecret, ProblemFactory problems, ObjectMapper objectMapper) {
        if (apiKey == null || apiKey.isBlank()) {
            throw new IllegalStateException("APP_API_KEY must be set");
        }
        this.apiKey = apiKey.getBytes(StandardCharsets.UTF_8);
        this.originSecret = (originSecret == null || originSecret.isBlank()) ? null : originSecret.getBytes(StandardCharsets.UTF_8);
        this.problems = problems;
        this.objectMapper = objectMapper;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String path = request.getRequestURI().substring(request.getContextPath().length());

        if (path.startsWith("/actuator")) {
            if (!isLoopback(request.getRemoteAddr())) {
                reject(response, ErrorCode.ORIGIN_NOT_VERIFIED, path);
                return;
            }
            chain.doFilter(request, response);
            return;
        }

        if (path.startsWith("/api/")) {
            if (originSecret != null && !matches(request.getHeader(ORIGIN_HEADER), originSecret)) {
                reject(response, ErrorCode.ORIGIN_NOT_VERIFIED, path);
                return;
            }
            if (!matches(request.getHeader(API_KEY_HEADER), apiKey)) {
                reject(response, ErrorCode.UNAUTHORIZED, path);
                return;
            }
        }
        chain.doFilter(request, response);
    }

    private static boolean matches(String provided, byte[] expected) {
        if (provided == null) {
            return false;
        }
        return MessageDigest.isEqual(provided.getBytes(StandardCharsets.UTF_8), expected);
    }

    private static boolean isLoopback(String remoteAddr) {
        if (remoteAddr == null) {
            return false;
        }
        try {
            return InetAddress.getByName(remoteAddr).isLoopbackAddress();
        } catch (UnknownHostException e) {
            return false;
        }
    }

    private void reject(HttpServletResponse response, ErrorCode code, String path) throws IOException {
        ProblemDetail problem = problems.build(code, code.defaultMessage(), List.of(), path);
        response.setStatus(code.status().value());
        response.setContentType(MediaType.APPLICATION_PROBLEM_JSON_VALUE);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        objectMapper.writeValue(response.getOutputStream(), problem);
    }
}
