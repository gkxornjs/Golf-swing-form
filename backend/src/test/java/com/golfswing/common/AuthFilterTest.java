package com.golfswing.common;

import static com.golfswing.support.Contracts.assertMatchesOpenApi;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MvcResult;

import com.golfswing.common.security.ApiKeyFilter;
import com.golfswing.support.IntegrationTestSupport;

/** X-Origin-Verify -> X-API-Key, in that order, on every /api/** request (openapi.yaml "요청 검사"). */
class AuthFilterTest extends IntegrationTestSupport {

    @Test
    void missingOriginHeader_403_evenWithApiKey() throws Exception {
        MvcResult res = mvc.perform(get("/api/v1/analyses").header(ApiKeyFilter.API_KEY_HEADER, API_KEY)).andReturn();
        assertThat(res.getResponse().getStatus()).isEqualTo(403);
        assertThat(json(res).get("code").asText()).isEqualTo("ORIGIN_NOT_VERIFIED");
        assertMatchesOpenApi("GET", "/api/v1/analyses", res.getResponse());
    }

    @Test
    void wrongOriginHeader_403() throws Exception {
        MvcResult res = mvc.perform(get("/api/v1/metrics")
                .header(ApiKeyFilter.ORIGIN_HEADER, "nope").header(ApiKeyFilter.API_KEY_HEADER, API_KEY)).andReturn();
        assertThat(res.getResponse().getStatus()).isEqualTo(403);
    }

    @Test
    void missingOrWrongApiKey_401() throws Exception {
        MvcResult missing = mvc.perform(get("/api/v1/analyses").header(ApiKeyFilter.ORIGIN_HEADER, ORIGIN_SECRET)).andReturn();
        assertThat(missing.getResponse().getStatus()).isEqualTo(401);
        assertThat(json(missing).get("code").asText()).isEqualTo("UNAUTHORIZED");
        assertThat(missing.getResponse().getContentType()).startsWith("application/problem+json");
        assertMatchesOpenApi("GET", "/api/v1/analyses", missing.getResponse());

        MvcResult wrong = mvc.perform(get("/api/v1/analyses")
                .header(ApiKeyFilter.ORIGIN_HEADER, ORIGIN_SECRET).header(ApiKeyFilter.API_KEY_HEADER, "wrong")).andReturn();
        assertThat(wrong.getResponse().getStatus()).isEqualTo(401);
    }

    @Test
    void validHeaders_pass() throws Exception {
        assertThat(mvc.perform(get("/api/v1/analyses").with(auth())).andReturn().getResponse().getStatus()).isEqualTo(200);
    }

    @Test
    void health_fromLoopbackWithoutHeaders_ok_butNotFromOutside() throws Exception {
        assertThat(mvc.perform(get("/actuator/health")).andReturn().getResponse().getStatus()).isEqualTo(200);
        MvcResult outside = mvc.perform(get("/actuator/health").with(r -> {
            r.setRemoteAddr("203.0.113.7");
            return r;
        })).andReturn();
        assertThat(outside.getResponse().getStatus()).isEqualTo(403);
    }
}
