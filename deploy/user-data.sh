#!/bin/bash
# User data do launch template poc-ead-lt (versão com o portal EaD).
# Roda como root no primeiro boot de cada instância criada pelo Auto Scaling Group.
# Antes de usar, troque os valores marcados como TROCAR.
set -euxo pipefail
exec > >(tee /var/log/user-data.log) 2>&1

REGION="us-east-1"
REPO="poc-ead-portal"                  # nome do repositório no ECR
TAG="v1"                               # versão da imagem; vira v2, v3... a cada release
DB_HOST="TROCAR-pelo-endpoint-do-rds"  # ex.: poc-ead-db.xxxxxxxx.us-east-1.rds.amazonaws.com
DB_USER="admin"
DB_NAME="eadportal"
SSM_PARAM="/poc-ead/db-password"       # parâmetro SecureString com a senha do banco

dnf install -y docker
systemctl enable --now docker

# Metadados da instância (IMDSv2), enviados ao contêiner como variáveis.
TOKEN=$(curl -s -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
IID=$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-id)
AZ=$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/placement/availability-zone)

ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
IMAGE="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${REPO}:${TAG}"

# A partir daqui o trace (-x) fica desligado, para a senha não aparecer no log.
set +x

# Senha do banco vem do SSM Parameter Store, e não do launch template.
DB_PASSWORD=$(aws ssm get-parameter --name "$SSM_PARAM" --with-decryption --query Parameter.Value --output text --region "$REGION")

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
docker pull "$IMAGE"

docker run -d --name ead --restart always -p 80:8000 \
  -e DB_HOST="$DB_HOST" -e DB_USER="$DB_USER" -e DB_NAME="$DB_NAME" -e DB_PASSWORD="$DB_PASSWORD" \
  -e APP_VERSION="$TAG" -e INSTANCE_ID="$IID" -e AZ="$AZ" \
  --log-driver=awslogs \
  --log-opt awslogs-region="$REGION" \
  --log-opt awslogs-group=/poc-ead/app \
  --log-opt awslogs-create-group=true \
  "$IMAGE"
