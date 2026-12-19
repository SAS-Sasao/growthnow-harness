# 本番の環境: AWS。iac-engineer が infra.yaml から埋める。反映は environment production の承認の後だけ。
# プロバイダの版は仮（確かめていない）。state は S3（バケットは init のとき -backend-config で渡す）。

terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0" # 仮
    }
  }
  backend "s3" {}
}

variable "region" {
  type    = string
  default = "ap-northeast-1" # 仮（infra.yaml の region）
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { managed_by = "terraform" }
  }
}
