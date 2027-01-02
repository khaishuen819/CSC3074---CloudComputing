# infra/cloudformation/

CloudFormation templates for the infrastructure.

| Template | Creates | Status |
|---|---|---|
| `network.yaml` | VPC, 2 public + 2 private subnets, Internet Gateway, route tables, S3 Gateway Endpoint, 4 security groups | Ready to test |
| App tier (planned) | Application Load Balancer, target group, launch template, Auto Scaling Group and scaling policy | Not started |

Templates take account-specific values (subnet IDs, bucket names, AMI IDs) as **parameters**, so the same template can be deployed into any team member's Learner Lab account.

Owner: Cloud Infrastructure Engineer

## Network stack: `network.yaml`

### Deploy (AWS Console, us-east-1)
1. Find the S3 prefix list ID: **VPC > Managed prefix lists**, the entry named `com.amazonaws.us-east-1.s3`. Copy its ID (starts with `pl-`).
2. Go to **CloudFormation > Create stack > With new resources**, choose **Upload a template file** and select `network.yaml`.
3. Stack name: `lostfound-network`. Paste the prefix list ID into `S3PrefixListId`. Keep the other defaults.
4. Keep the default options, create the stack and wait for `CREATE_COMPLETE`.

### Check
| Check | Where | Expected |
|---|---|---|
| Stack created | CloudFormation > Outputs | 9 IDs listed |
| Subnets | VPC > Subnets | 4 subnets: 2 in us-east-1a, 2 in us-east-1b |
| Public routing | Route table `lostfound-public-rt` | `0.0.0.0/0` goes to the Internet Gateway |
| Private routing | Route table `lostfound-private-rt` | No `0.0.0.0/0` route; one route from the S3 prefix list to the endpoint |
| Security groups | Outbound rules of all 4 groups | No rule allows all traffic to `0.0.0.0/0` |

### Outputs for other stacks
`VpcId`, `PublicSubnet1Id`, `PublicSubnet2Id`, `PrivateSubnet1Id`, `PrivateSubnet2Id`, `AlbSecurityGroupId`, `Ec2SecurityGroupId`, `RdsSecurityGroupId`, `VpceSecurityGroupId`

Copy these into the parameters of the other stacks. They are also exported as `lostfound-<OutputName>`.

### Delete
Delete any stack that uses these resources first, then delete `lostfound-network`. CloudFormation cannot remove a VPC or security group that is still in use.
