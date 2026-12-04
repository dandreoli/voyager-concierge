variable "project_id" {
  description = "Target Google Cloud Project ID."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region for Cloud Run and Vertex AI."
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service name for Voyager Concierge."
  type        = string
  default     = "voyager-concierge"
}

variable "container_image" {
  description = "Full container image URI in Artifact Registry."
  type        = string
}

variable "coordinator_model" {
  description = "Workhorse Gemini model for root orchestration and HITL flows."
  type        = string
  default     = "gemini-4-hydrogen"
}

variable "fast_model" {
  description = "Low-latency Gemini model for parallel catalog research."
  type        = string
  default     = "gemini-3.8-flash"
}

variable "reasoning_model" {
  description = "Frontier reasoning Gemini model for itinerary synthesis and critique."
  type        = string
  default     = "gemini-4-neon"
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud Sensitive Data Protection (DLP) API scrubbing."
  type        = bool
  default     = true
}

variable "min_instances" {
  description = "Minimum Cloud Run container instances."
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Maximum Cloud Run container instances."
  type        = number
  default     = 5
}
