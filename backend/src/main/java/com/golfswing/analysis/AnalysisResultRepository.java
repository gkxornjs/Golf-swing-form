package com.golfswing.analysis;

import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface AnalysisResultRepository extends JpaRepository<AnalysisResultEntity, UUID> {
}
