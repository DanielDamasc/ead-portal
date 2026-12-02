# Portal EaD (PoC)

Aplicação que simula a plataforma EaD da IES na prova de conceito do trabalho final de Computação em Nuvem e IoT.

Cada instância EC2 do Auto Scaling Group roda este app em um contêiner Docker, atrás de um Application Load Balancer, e todas falam com o mesmo banco MySQL no Amazon RDS (subnet privada).

## Estrutura

- `app/app.py`: aplicação Flask (cursos, matrícula, health checks).
- `app/templates/index.html`: página única.
- `Dockerfile` e `requirements.txt`: imagem do contêiner (Gunicorn na porta 8000).
- `deploy/user-data.sh`: script de inicialização das instâncias (baixa a imagem do ECR e sobe o contêiner).

## Rotas

| Rota | Função |
| --- | --- |
| `/` | Cursos lidos do MySQL, formulário de matrícula e matrículas recentes. |
| `/matricula` (POST) | Grava uma matrícula no banco. |
| `/saude` | Health check do ALB. Não consulta o banco. |
| `/saude/db` | Verificação do banco, para diagnóstico e demonstração. |
| `/info` | Versão, instância, zona e servidor, em JSON. |

## Variáveis de ambiente

`DB_HOST`, `DB_PORT` (3306), `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `APP_VERSION`, `INSTANCE_ID`, `AZ`.
A senha do banco nunca vai para o repositório: fica no SSM Parameter Store e é lida pela instância no boot.

## Ciclo de versões

1. Alterar o código e fazer o commit.
2. Gerar a imagem com uma nova tag (`v2`) e enviar ao ECR.
3. Criar uma nova versão do launch template com `TAG="v2"` no user data.
4. Iniciar um Instance Refresh no Auto Scaling Group, que troca as instâncias uma a uma, sem indisponibilidade.
