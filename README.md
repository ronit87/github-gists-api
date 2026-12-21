# GitHub Public Gists API

A small Python HTTP API that fetches a GitHub user's public Gists. The application uses Python's standard-library HTTP server and exposes Prometheus metrics through the Prometheus Python client.

## API

- `GET /<username>` - returns the user's public Gists.
- `GET /health` - lightweight health endpoint for Kubernetes probes.
- `GET /metrics` - Prometheus metrics.
- `400` - invalid GitHub username.
- `404` - unsupported route or GitHub user not found.
- `502` - GitHub API/network/response error.

The outbound GitHub API request has a five-second timeout. No GitHub token is required for public Gists.

## Run and test locally

Python 3.13 is used in the container image.

```bash
python -m pip install -r requirements.txt
python app.py
```

In another terminal:

```bash
curl http://localhost:8080/health
curl http://localhost:8080/octocat
curl http://localhost:8080/metrics
python -m unittest discover -s tests -v
```

The tests mock the GitHub API and do not depend on external network access or GitHub rate limits.

## Deploy to the local Minikube cluster with Helm and Argo CD

Prerequisites:
- Minikube profile `sre-task` is running.
- Docker driver is configured.
- Helm 3 is installed.
- Argo CD is installed in namespace `argocd`.
- kube-prometheus-stack is installed in namespace `monitoring` as Helm release `kps`.
- The Prometheus Operator CRDs are installed.

The checked-in Argo CD Application tracks the feature branch `feat/minikube-helm-argocd-prometheus`.

### 1. Build the image inside Minikube

From the repository root:

```powershell
minikube image build -p sre-task -t github-gists-api:1.0.0 .
minikube image ls -p sre-task
```

The Helm values use `imagePullPolicy: IfNotPresent`; no registry credentials or `imagePullSecrets` are needed for this local setup.

### 2. Validate the Helm chart

```powershell
helm lint ./helm/github-gists-api
helm template github-gists-api ./helm/github-gists-api --namespace github-gists
```

### 3. Create the Argo CD Application

```powershell
kubectl apply -f ./argocd/application.yaml
kubectl get applications -n argocd
kubectl get pods -n github-gists
```

Argo CD syncs the Helm chart from Git and creates the `github-gists` namespace. Automated sync, pruning and self-healing are enabled.

### 4. Test the application

```powershell
kubectl port-forward svc/github-gists-api 8080:80 -n github-gists
```

In another terminal:

```powershell
curl.exe http://localhost:8080/health
curl.exe http://localhost:8080/octocat
curl.exe http://localhost:8080/metrics
```

### 5. Verify Prometheus scraping

The Helm chart creates a `ServiceMonitor` in the application namespace. It has the label `release: kps` to match the kube-prometheus-stack Prometheus selector.

Check the object:

```powershell
kubectl get servicemonitor -n github-gists
kubectl describe servicemonitor github-gists-api -n github-gists
```

Open Prometheus using:

```powershell
kubectl port-forward svc/kps-kube-prometheus-stack-prometheus 9090:9090 -n monitoring
```

Browse to `http://localhost:9090/targets` and check that the application target is `UP`.

Useful PromQL queries:

```promql
rate(github_gists_http_requests_total[5m])
```

```promql
histogram_quantile(
  0.95,
  sum by (le) (rate(github_gists_http_request_duration_seconds_bucket[5m]))
)
```

```promql
github_gists_http_requests_in_progress
```

Infrastructure metrics remain provided by kube-prometheus-stack (node-exporter, kube-state-metrics and Kubernetes control-plane metrics).

## GitOps image update workflow

Argo CD deploys the Helm chart; it does not build the container image. For a new application image, build and load the image into Minikube first, update `image.tag` in `helm/github-gists-api/values.yaml`, then commit and push the change. Use a new immutable image tag for each version rather than reusing `1.0.0`.

## Design notes

- The application runs as UID/GID 10001, with a read-only root filesystem, no privilege escalation, dropped Linux capabilities and an unmounted service-account token.
- Kubernetes startup, readiness and liveness probes use `/health`.
- The Service is ClusterIP; use port-forward for local access.
- Prometheus labels use a bounded endpoint label (not the raw username) to avoid high-cardinality time series.
- No Jenkins, GitHub Actions or other CI/CD pipeline configuration is required for this deployment.
