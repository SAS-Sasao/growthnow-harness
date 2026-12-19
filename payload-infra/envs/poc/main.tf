# PoC の環境: Vercel（アプリ）と Neon（PostgreSQL）。iac-engineer が infra.yaml から埋める。
# プロバイダの版は仮（確かめていない）。Neon の Terraform のプロバイダは公式のものがあるか未確認のため、
# コミュニティの kislerdm/neon を仮に置く。backend（state の置き場所）は未決で、init のときに -backend-config で渡す。

terraform {
  required_version = ">= 1.9"
  required_providers {
    vercel = {
      source  = "vercel/vercel"
      version = "~> 3.0" # 仮
    }
    neon = {
      source  = "kislerdm/neon"
      version = "~> 0.6" # 仮
    }
  }
}

provider "vercel" {} # VERCEL_API_TOKEN を環境変数から読む（workflow の secret）
provider "neon" {}   # NEON_API_KEY を環境変数から読む（workflow の secret）

variable "project_name" {
  type        = string
  description = "Vercel と Neon のプロジェクト名（infra.yaml から）"
  default     = "poc-app"
}

# resource "neon_project" "app" { name = var.project_name }
# resource "vercel_project" "app" { name = var.project_name, framework = null, root_directory = "poc" }

output "app_url" {
  description = "疎通を確かめる URL（作ったら値を入れる）"
  value       = ""
}
