# One Ubuntu VM on AWS running the whole system with Docker Compose.
terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

variable "region" { default = "ap-southeast-1" }
variable "ssh_public_key" { type = string }
variable "admin_cidr" { description = "Your IP for SSH, e.g. 203.0.113.5/32" }
variable "repo_url" { default = "https://github.com/Umnoon/FDE.git" }

provider "aws" { region = var.region }

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_key_pair" "admin" {
  key_name   = "support-agent"
  public_key = var.ssh_public_key
}

resource "aws_security_group" "app" {
  name = "support-agent"
  ingress {
    description = "API"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description = "SSH. GitHub deploys also need to reach this."
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "app" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = "t3.small"
  key_name               = aws_key_pair.admin.key_name
  vpc_security_group_ids = [aws_security_group.app.id]
  user_data              = "#!/bin/bash\n${replace(file("${path.module}/../setup.sh"), "$1", var.repo_url)}"
  root_block_device { volume_size = 20 }
  tags = { Name = "support-agent" }
}

output "url" { value = "http://${aws_instance.app.public_ip}:8000" }
