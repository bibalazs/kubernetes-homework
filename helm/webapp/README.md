# kp4cgqhw Helm Chart

Helm chart for the Two-Tier Web Application (Nginx frontend, Python backend, HPA, and Python load generator).

## Deployment

Use the root deployment script to install or upgrade the release in the `kp4cgq` namespace:

```bash
./deploy.sh
```

All parameters (images, replicas, ports, resource requests/limits, HPA thresholds, and load generator settings) can be configured in `values.yaml`.