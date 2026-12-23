# BANKNEXUS AI – Cloud-Based Banking Data Analytics and Reporting System

An intelligent, cloud-native banking analytics, risk monitoring, and automated reporting platform built with **Python Flask**, **Boto3**, **Amazon EC2**, **Amazon DynamoDB**, **AWS IAM**, and **Amazon SNS**.

> **Academic Demonstration Prototype:** No real payments or real customer banking data are used.

## Architecture

```
Browser (HTML5/CSS3/JS + Chart.js)
        │
        ▼
Amazon EC2 (Python Flask + Gunicorn + Boto3)
        │  (IAM Instance Profile — zero hardcoded credentials)
        ├──► Amazon DynamoDB (6 tables)
        └──► Amazon SNS (Real-time risk & transaction alerts)
```

## Project Structure

```
/home/antigravity/
├── app.py                   # Single-file Flask + Boto3 backend
├── requirements.txt         # Python dependencies
├── README.md                # Documentation & AWS deployment guide
├── .gitignore
├── templates/
│   └── index.html           # Responsive SPA frontend
├── static/
│   ├── css/style.css        # Futuristic glassmorphism styling
│   └── js/script.js         # API integration, charts, AI chat, canvas animation
└── instance/
    └── demo_data.json       # Auto-generated persistent local demo storage
```

## Demo Credentials

- **Customer:** `arjun.mehta@banknexus.ai` / `demo123`
- **Admin:** `admin@banknexus.ai` / `admin123`

## Local Setup & Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

The app starts on `http://127.0.0.1:5000` in **Local Demo Mode** automatically when AWS credentials or DynamoDB tables are not reachable. All records persist in `instance/demo_data.json`, and SNS notifications are simulated and logged.

## DynamoDB Table Design

| Table Name | Partition Key | Type |
|---|---|---|
| `BankNexusCustomers` | `customer_id` | String |
| `BankNexusAccounts` | `account_id` | String |
| `BankNexusTransactions` | `transaction_id` | String |
| `BankNexusFraudAlerts` | `alert_id` | String |
| `BankNexusLoans` | `loan_id` | String |
| `BankNexusNotifications` | `notification_id` | String |

Create tables via AWS CLI:

```bash
for TBL_PK in \
  "BankNexusCustomers:customer_id" \
  "BankNexusAccounts:account_id" \
  "BankNexusTransactions:transaction_id" \
  "BankNexusFraudAlerts:alert_id" \
  "BankNexusLoans:loan_id" \
  "BankNexusNotifications:notification_id"; do
  TBL="${TBL_PK%%:*}"
  PK="${TBL_PK##*:}"
  aws dynamodb create-table \
    --table-name "$TBL" \
    --attribute-definitions AttributeName="$PK",AttributeType=S \
    --key-schema AttributeName="$PK",KeyType=HASH \
    --billing-mode PAY_PER_REQUEST
done
```

## IAM Role & Least-Privilege Policy

Attach an IAM Role (EC2 Instance Profile) with the following policy—**never hardcode access keys**:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dynamodb:Scan",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:DescribeTable"
      ],
      "Resource": "arn:aws:dynamodb:*:*:table/BankNexus*"
    },
    {
      "Effect": "Allow",
      "Action": ["sns:Publish"],
      "Resource": "arn:aws:sns:*:*:banknexus-alerts"
    }
  ]
}
```

## Amazon SNS Setup

```bash
aws sns create-topic --name banknexus-alerts
aws sns subscribe --topic-arn <TOPIC_ARN> --protocol email --notification-endpoint your-email@example.com
```

## Environment Variables (Non-Secret)

| Variable | Default | Description |
|---|---|---|
| `AWS_REGION` | `ap-south-1` | AWS region for DynamoDB & SNS |
| `USE_AWS` | `auto` | `true`, `false`, or `auto` |
| `SNS_TOPIC_ARN` | `""` | ARN of your Amazon SNS topic |
| `DYNAMODB_CUSTOMERS_TABLE` | `BankNexusCustomers` | Customers table name |
| `DYNAMODB_ACCOUNTS_TABLE` | `BankNexusAccounts` | Accounts table name |
| `DYNAMODB_TRANSACTIONS_TABLE` | `BankNexusTransactions` | Transactions table name |
| `DYNAMODB_FRAUD_ALERTS_TABLE` | `BankNexusFraudAlerts` | Fraud alerts table name |
| `DYNAMODB_LOANS_TABLE` | `BankNexusLoans` | Loans table name |
| `DYNAMODB_NOTIFICATIONS_TABLE` | `BankNexusNotifications` | Notifications table name |
| `PORT` | `5000` | Server port |

## AWS EC2 Deployment Steps

1. Launch an Ubuntu 24.04 or Amazon Linux 2023 EC2 instance with the IAM role attached.
2. Open inbound TCP port `5000` (or `80`/`443` behind Nginx) in the Security Group.
3. Clone/upload the project, create `.venv`, and install `requirements.txt`.
4. Export `AWS_REGION`, `SNS_TOPIC_ARN`, and `USE_AWS=true`.
5. Run with Gunicorn: `gunicorn -w 2 -b 0.0.0.0:5000 app:app`.
