// Aliases over generated contract types. Never hand-write API shapes here — only re-export.
import type { components } from './generated/openapi'
import type {
  AnalysisDetail as GenAnalysisDetail,
  BaselineComparison as GenBaselineComparison,
} from './generated/analysis-result'

type S = components['schemas']

export type Problem = S['Problem']
export type ErrorCode = S['ErrorCode']
export type CameraView = S['CameraView']
export type ClubType = S['ClubType']
export type Handedness = S['Handedness']
export type AnalysisStatusCode = S['AnalysisStatusCode']
export type AnalysisStatus = S['AnalysisStatus']
export type AnalysisFailure = S['AnalysisFailure']
export type AnalysisListItem = S['AnalysisListItem']
export type AnalysisListSummary = NonNullable<S['AnalysisListSummary']>
export type AnalysisPage = S['AnalysisPage']
export type AnalysisResult = S['AnalysisResult']
export type DiagnosisResult = S['DiagnosisResult']
export type DiagnosisSummary = S['DiagnosisSummary']
export type DiagnosisCheck = S['DiagnosisCheck']
export type DiagnosisWarning = S['DiagnosisWarning']
export type PhaseScore = S['PhaseScore']
export type PhaseDeduction = S['PhaseDeduction']
export type PhaseScoreBrief = S['PhaseScoreBrief']
export type PhaseId = S['PhaseId']
export type TopImprovement = S['TopImprovement']
export type Verdict = S['Verdict']
export type MetricUnit = S['MetricUnit']
export type SwingEvent = S['SwingEvent']
export type MetricCatalog = S['MetricCatalog']
export type MetricDefinition = S['MetricDefinition']
export type MetricPhase = S['MetricPhase']
export type MetricSource = S['MetricSource']
export type MetricHistory = S['MetricHistory']
export type MetricHistoryItem = S['MetricHistoryItem']
export type CreateUploadUrlRequest = S['CreateUploadUrlRequest']
export type CreateUploadUrlResponse = S['CreateUploadUrlResponse']
export type RequestAnalysisRequest = S['RequestAnalysisRequest']
export type ScoreScheme = S['ScoreScheme']

/** detail.json (AI contract $defs/analysisDetail) — fetched directly from S3 via presigned URL. */
export type AnalysisDetail = GenAnalysisDetail
/** result.json baselineComparison (AI contract). The OpenAPI copy describes it as a loose object. */
export type BaselineComparison = GenBaselineComparison
