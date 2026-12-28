package com.golfswing;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class GolfApiApplication {

    public static void main(String[] args) {
        SpringApplication.run(GolfApiApplication.class, args);
    }
}
