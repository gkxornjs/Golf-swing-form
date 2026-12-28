package com.golfswing.user;

import java.util.UUID;

import org.springframework.stereotype.Component;

import com.golfswing.analysis.Handedness;

/**
 * Resolves "me". There is no login: the server has exactly one seeded user (V1__init.sql),
 * and the API never exposes userId (openapi.yaml "공통 규칙").
 */
@Component
public class CurrentUser {

    /** Must match the seed row in V1__init.sql. */
    public static final UUID SEED_USER_ID = UUID.fromString("00000000-0000-4000-8000-000000000001");

    private final AppUserRepository users;

    public CurrentUser(AppUserRepository users) {
        this.users = users;
    }

    public UUID id() {
        return SEED_USER_ID;
    }

    public Handedness defaultHandedness() {
        return users.findById(SEED_USER_ID).map(AppUser::getHandedness).orElse(Handedness.RIGHT);
    }
}
