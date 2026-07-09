variable "project_name" {
  type        = string
  description = "Name of the project used for naming resources."
  default     = "ragagent"
}

variable "environment" {
  type        = string
  description = "Environment (dev, prod, etc.)"
  default     = "dev"
}

variable "location" {
  type        = string
  description = "Azure region"
  default     = "eastus2"
}

variable "tags" {
  type        = map(string)
  description = "Tags to apply to resources"
  default = {
    Project = "Azure RAG Agent"
  }
}
