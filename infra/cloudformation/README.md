# infra/cloudformation/

CloudFormation templates for the infrastructure.

Planned templates:
- Network: VPC, public and private subnets across 2 Availability Zones, route tables, S3 Gateway Endpoint
- Load balancing and scaling: Application Load Balancer, target group, launch template, Auto Scaling Group and scaling policy

Templates take account-specific values (subnet IDs, bucket names, AMI IDs) as **parameters**, so the same template can be deployed into any team member's Learner Lab account.

Owner: Cloud Infrastructure Engineer
