# Azure Infrastructure

Terraform configuration for the Azure RAG Agent.

## Resources

This module provisions:

- Azure Resource Group
- Azure Storage Account
- Blob containers:
  - `raw`
  - `processed`
- Azure Queue:
  - `ingest-jobs`
- Azure AI Search
- Azure OpenAI account and deployments
- Azure AI Document Intelligence
- Log Analytics and Application Insights
- Linux Azure Function App

## Prerequisites

- Terraform CLI
- Azure CLI
- Authenticated Azure session:

```bash
az login
az account set --subscription "<subscription-id>"
```

## Usage

From this directory:

```bash
cp terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`, then:

```bash
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

Inspect outputs:

```bash
terraform output
terraform output -raw storage_account_connection_string
terraform output -raw search_service_key
terraform output -raw openai_key
terraform output -raw document_intelligence_key
```

Use these values to fill the root `.env` file.

## Cleanup

```bash
terraform destroy
```

## Local State And Secrets

Terraform creates provider caches, plan files, state files, and local variable files while you work. These artifacts are specific to one Azure environment and may contain sensitive values.

The root `.gitignore` excludes those generated files. To reproduce the infrastructure on another machine, start from `terraform.tfvars.example`, run Terraform again, and use `terraform output` to populate the root `.env`.

## Model Availability

Azure OpenAI deployments depend on region and quota. If deployment fails, check model availability for your chosen region and update `main.tf` plus the root `.env.example` deployment names accordingly.
