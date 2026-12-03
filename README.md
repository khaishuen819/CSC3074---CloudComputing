# Campus Lost & Found — Cloud-Native Web App on AWS

CSC3074 Cloud Computing — Final Group Project (Scalable Application Architecture)

A simple campus Lost & Found board. Students post lost or found items with a photo, browse and search posts, and an admin marks items as claimed. The app itself is deliberately small; the focus of the project is a **scalable, highly available and secure AWS architecture** around it.

## Features
- Post a lost or found item: title, description, location and a photo
- Browse and search posts
- Mark an item as "claimed" (admin login)

## Architecture (planned)
| Layer | AWS service | Purpose |
|---|---|---|
| Compute | Amazon EC2 (t3.micro) in an Auto Scaling Group | Runs the Flask app |
| Load balancing | Application Load Balancer | Spreads traffic across instances; `/health` health check |
| Scaling & availability | EC2 Auto Scaling across 2 Availability Zones | Min 2 / max 4 instances, target tracking on CPU |
| Object storage | Amazon S3 | Stores item photos |
| Database | Amazon RDS for MySQL | Stores item posts |
| Networking | VPC with public and private subnets in 2 AZs, S3 Gateway Endpoint | Isolates app and database tiers |
| Security | Security groups, IAM instance profile, encryption at rest | Restricts traffic and access between services |
| Monitoring | Amazon CloudWatch (+ SNS alerts) | Metrics, alarms, notifications |

Region: `us-east-1`. Deployed on AWS Academy Learner Lab.

> The architecture diagram will be added to this README once finalised.

## Repository structure
| Folder | Contents | Owner |
|---|---|---|
| `app/` | Flask application (routes, templates, S3 and RDS integration) | Application Developer |
| `lambda/` | Lambda function(s), e.g. photo thumbnail generator | Application Developer |
| `infra/cloudformation/` | CloudFormation templates (network, load balancer, Auto Scaling) | Cloud Infrastructure Engineer |
| `infra/scripts/` | AMI setup and EC2 user data scripts | Cloud Infrastructure Engineer |
| `security/` | IAM policy documents, security group design | Security & Operations Engineer |
| `tests/` | Load tests, failover tests, connectivity test cases | Security & Operations Engineer |

## Team
| Role | Member |
|---|---|
| Cloud Infrastructure Engineer | _TBC_ |
| Application Developer | _TBC_ |
| Security & Operations Engineer | _TBC_ |

## Configuration
1. Copy `.env.example` to `.env`.
2. Fill in the real values in `.env`.
3. **Never commit `.env`.** It is listed in `.gitignore`.

On EC2, AWS access comes from the instance profile (IAM role). AWS access keys are never stored in this repository or in `.env`.

## Deployment
_Step-by-step deployment guide to be added as the infrastructure is built._

Planned order:
1. Network stack (VPC, subnets, route tables, S3 Gateway Endpoint)
2. Security groups
3. S3 bucket and RDS database
4. Custom AMI and launch template
5. Application Load Balancer, target group and Auto Scaling Group
6. CloudWatch alarms and SNS notifications

## Team workflow
- **Branches:** never work directly on `main`. Create a branch per task, named `<area>/<task>`, e.g. `infra/vpc`, `app/photo-upload`, `security/sg-rules`.
- **Pull requests:** merge into `main` through a pull request reviewed by another team member.
- **Before starting work:** pull the latest `main`.
- **Commit messages:** short and specific, e.g. `Add VPC template with 2 public and 2 private subnets`.
- **Your own account:** every member commits from their own GitHub account.

## Security rules
This repository is **public**. Never commit:
- AWS access keys, secret keys or session tokens (including Learner Lab "AWS Details" credentials)
- Passwords, database credentials or the Flask secret key
- `.env` files, `.pem` / `.ppk` key files, `labsuser*` files

If a secret is committed by mistake, tell the team immediately. Deleting the file is not enough, because it stays in the Git history; the secret must be rotated.

## Cost control (Learner Lab)
- Delete the load balancer and Auto Scaling Group, and stop the RDS instance, after each work session.
- Keep the Auto Scaling maximum small (Learner Lab allows at most 9 running instances).
