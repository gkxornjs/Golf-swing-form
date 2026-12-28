// Contract examples used verbatim by the mock API. Sources:
//  - contracts/messages/analysis-result.example.json (result.json 0.4.0)
//  - contracts/rules/swing-metrics.catalog.json (GET /metrics)
//  - contracts/api/openapi.yaml response examples (list, status, upload URL, errors)
import { parse } from 'yaml'
import resultExampleJson from '../../../contracts/messages/analysis-result.example.json'
import catalogJson from '../../../contracts/rules/swing-metrics.catalog.json'
import openapiRaw from '../../../contracts/api/openapi.yaml?raw'
import type { AnalysisPage, DiagnosisResult, MetricCatalog, MetricHistory, Problem, CreateUploadUrlResponse } from '../api/types'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const spec: any = parse(openapiRaw)
const p = spec.paths

export const resultExample = resultExampleJson as unknown as DiagnosisResult
export const catalog = catalogJson as unknown as MetricCatalog
export const listExample = p['/analyses'].get.responses['200'].content['application/json'].example as AnalysisPage
export const historyExample = p['/metrics/{metricId}/history'].get.responses['200'].content['application/json']
  .example as MetricHistory
export const uploadUrlExample = p['/videos/upload-url'].post.responses['201'].content['application/json']
  .example as CreateUploadUrlResponse
export const problemExamples = {
  unauthorized: spec.components.responses.Unauthorized.content['application/problem+json'].example as Problem,
  fileTooLarge: spec.components.responses.ValidationFailed.content['application/problem+json'].example as Problem,
  notFound: spec.components.responses.NotFound.content['application/problem+json'].example as Problem,
  uploadNotFound: p['/videos/{videoId}/analyses'].post.responses['409'].content['application/problem+json'].example as Problem,
  baselineViewMismatch: p['/videos/{videoId}/analyses'].post.responses['422'].content['application/problem+json'].examples
    .viewMismatch.value as Problem,
  baselineNotCompleted: p['/videos/{videoId}/analyses'].post.responses['422'].content['application/problem+json'].examples
    .notCompleted.value as Problem,
  notCompleted: p['/analyses/{analysisId}/result'].get.responses['409'].content['application/problem+json'].example as Problem,
}
