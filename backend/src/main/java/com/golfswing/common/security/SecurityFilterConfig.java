package com.golfswing.common.security;

import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.common.config.AppProperties;
import com.golfswing.common.error.ProblemFactory;

@Configuration
public class SecurityFilterConfig {

    public static final int ORDER = 0;

    @Bean
    public FilterRegistrationBean<ApiKeyFilter> apiKeyFilter(AppProperties props, ProblemFactory problems,
                                                             ObjectMapper objectMapper) {
        FilterRegistrationBean<ApiKeyFilter> bean = new FilterRegistrationBean<>(
                new ApiKeyFilter(props.apiKey(), props.originVerifySecret(), problems, objectMapper));
        bean.setOrder(ORDER);
        bean.addUrlPatterns("/*");
        return bean;
    }
}
