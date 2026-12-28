package com.golfswing.common.config;

import java.util.List;

import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;
import org.springframework.web.filter.CorsFilter;

/**
 * CORS for local development only (prod is same-origin behind CloudFront, openapi.yaml "공통 규칙").
 * Runs before the API key filter so that preflight requests are answered without credentials.
 */
@Configuration
@Profile("local")
public class LocalCorsConfig {

    public static final int ORDER = -100;

    @Bean
    public FilterRegistrationBean<CorsFilter> localCorsFilter(AppProperties props) {
        List<String> origins = props.corsAllowedOriginsOrEmpty();
        CorsConfiguration cors = new CorsConfiguration();
        cors.setAllowedOrigins(origins);
        cors.setAllowedMethods(List.of("GET", "HEAD", "POST", "PUT", "OPTIONS"));
        cors.setAllowedHeaders(List.of("*"));
        cors.setExposedHeaders(List.of("ETag", "Location", "Content-Length", "Content-Range", "Accept-Ranges"));
        cors.setMaxAge(3000L);

        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        if (!origins.isEmpty()) {
            source.registerCorsConfiguration("/api/**", cors);
            source.registerCorsConfiguration("/local-s3/**", cors);
        }
        FilterRegistrationBean<CorsFilter> bean = new FilterRegistrationBean<>(new CorsFilter(source));
        bean.setOrder(ORDER);
        return bean;
    }
}
