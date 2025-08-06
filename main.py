from fastapi import FastAPI, Request, Form, status, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
import requests
from pydantic import BaseModel
import logging
from typing import Optional, List
from datetime import datetime 
from datetime import datetime
import json

app = FastAPI()
templates = Jinja2Templates(directory="templates")

HARNESS_ACCOUNT_ID = "GPkYFi-SSEy0it1gqjmrdw"
HARNESS_API_KEY = "pat.GPkYFi-SSEy0it1gqjmrdw.689196d88844c224621bbdea.cltxDOuddJpbvaizGYZ3"
ORG_ID = "default"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__) 

def timestamp_to_datetime(value):
    try:
        # assuming value is a UNIX timestamp in milliseconds
        return datetime.utcfromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return "N/A"

# Register the filter on the same templates env instance
templates.env.filters["timestamp_to_datetime"] = timestamp_to_datetime

def get_harness_headers(content_type="application/json"):
    return {
        "x-api-key": HARNESS_API_KEY,
        "Harness-Account": HARNESS_ACCOUNT_ID,
        "Content-Type": content_type
    }
class PipelineRunRequest(BaseModel):
    org: str
    project: str
    pipeline_identifier: str
    runtime_input_yaml: str


@app.get("/", response_class=HTMLResponse)
def root_redirect():
    return RedirectResponse(url="/projects")

@app.get("/projects", response_class=HTMLResponse)
def list_projects(request: Request):
    url = f"https://app.harness.io/gateway/ng/api/projects?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        content = response.json()
        projects_data = content.get("data", {}).get("content", [])

        projects = [
            {
                "name": project["project"].get("name"),
                "identifier": project["project"].get("identifier")
            }
            for project in projects_data
        ]

        return templates.TemplateResponse("project_list.html", {
            "request": request,
            "projects": projects
        })

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching projects: {e}")
        return templates.TemplateResponse("project_list.html", {
            "request": request,
            "projects": [],
            "error": str(e)
        })

@app.get("/projects/{project_id}/pipelines", response_class=HTMLResponse)
def list_pipelines(request: Request, project_id: str):
    pipelines_url = f"https://app.harness.io/v1/orgs/{ORG_ID}/projects/{project_id}/pipelines"
    executions_base_url = f"https://app.harness.io/pipeline/api/pipelines"
    headers = get_harness_headers()

    try:
        # Get pipelines
        response = requests.get(pipelines_url, headers=headers, params={"page": 0, "limit": 20})
        response.raise_for_status()
        content = response.json()
        pipelines_data = content if isinstance(content, list) else content.get("data", {}).get("content", [])

        pipelines = []
        for p in pipelines_data:
            pipeline_name = p.get("name")
            pipeline_id = p.get("identifier")

            # Get executions for the pipeline
            executions_url = (
                f"{executions_base_url}/{pipeline_id}/executions"
                f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
                f"&orgIdentifier={ORG_ID}"
                f"&projectIdentifier={project_id}"
                f"&page=0&limit=50"
            )

            exec_resp = requests.get(executions_url, headers=headers)
            if exec_resp.status_code != 200:
                total_exec = 0
                failure_count = 0
                last_success = None
            else:
                exec_data = exec_resp.json()
                executions = exec_data.get("data", {}).get("content", [])

                total_exec = len(executions)
                failure_count = sum(1 for e in executions if e.get("status") in ["Failed", "Aborted", "Errored"])

                successful_execs = [e for e in executions if e.get("status") == "Succeeded"]
                if successful_execs:
                    last_success_ts = max(e.get("endTs", 0) for e in successful_execs)
                    last_success = datetime.utcfromtimestamp(last_success_ts / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
                else:
                    last_success = "N/A"

            pipelines.append({
                "name": pipeline_name,
                "identifier": pipeline_id,
                "total_executions": total_exec,
                "failure_count": failure_count,
                "last_success_time": last_success,
            })

        return templates.TemplateResponse("pipeline_list.html", {
            "request": request,
            "project_id": project_id,
            "pipelines": pipelines
        })

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching pipelines: {e}")
        return templates.TemplateResponse("pipeline_list.html", {
            "request": request,
            "project_id": project_id,
            "pipelines": [],
            "error": str(e)
        })

@app.get("/projects/{project_id}/pipelines/create", response_class=HTMLResponse)
def pipeline_create_form(request: Request, project_id: str):
    return templates.TemplateResponse("pipeline_create.html", {
        "request": request,
        "project_id": project_id
    })

@app.post("/projects/{project_id}/pipelines/create", response_class=HTMLResponse)
def create_pipeline(
    request: Request,
    project_id: str,
    name: str = Form(...),
    identifier: str = Form(...),
    description: str = Form("")
):
    url = "https://app.harness.io/pipeline/api/pipelines/v2"

    pipeline_yaml = f"""pipeline:
  name: {name}
  identifier: {identifier}
  allowStageExecutions: false
  projectIdentifier: {project_id}
  orgIdentifier: {ORG_ID}
  tags: {{}}
  stages:
    - stage:
        name: Sample Stage
        identifier: Sample_Stage
        description: ""
        type: Approval
        spec:
          execution:
            steps:
              - step:
                  name: Approval Step
                  identifier: Approval_Step
                  type: HarnessApproval
                  timeout: 1d
                  spec:
                    approvalMessage: |-
                      Please review the following information
                      and approve the pipeline progression
                    includePipelineExecutionHistory: true
                    approvers:
                      minimumCount: 1
                      disallowPipelineExecutor: false
                      userGroups: <+input>
                    approverInputs: []
              - step:
                  type: ShellScript
                  name: ShellScript Step
                  identifier: ShellScript_Step
                  spec:
                    shell: Bash
                    onDelegate: true
                    source:
                      type: Inline
                      spec:
                        script: <+input>
                    environmentVariables: []
                    outputVariables: []
                    executionTarget: {{}}
                  timeout: 10m
        tags: {{}}
    - stage:
        name: Sample Deploy Stage
        identifier: Sample_Deploy_Stage
        description: ""
        type: Deployment
        spec:
          serviceConfig:
            serviceRef: <+input>
            serviceDefinition:
              spec:
                variables: []
              type: Kubernetes
          infrastructure:
            environmentRef: <+input>
            infrastructureDefinition:
              type: KubernetesDirect
              spec:
                connectorRef: <+input>
                namespace: <+input>
                releaseName: release-<+INFRA_KEY>
            allowSimultaneousDeployments: false
          execution:
            steps:
              - step:
                  name: Rollout Deployment
                  identifier: rolloutDeployment
                  type: K8sRollingDeploy
                  timeout: 10m
                  spec:
                    skipDryRun: false
            rollbackSteps:
              - step:
                  name: Rollback Rollout Deployment
                  identifier: rollbackRolloutDeployment
                  type: K8sRollingRollback
                  timeout: 10m
                  spec: {{}}
        tags: {{}}
        failureStrategies:
          - onFailure:
              errors:
                - AllErrors
              action:
                type: StageRollback
"""

    headers = {
        "x-api-key": HARNESS_API_KEY,
        "Content-Type": "application/yaml"
    }

    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
        "branch": "string",
        "repoIdentifier": "string",
        "rootFolder": "string",
        "filePath": "string",
        "commitMsg": "string",
        "isNewBranch": "false",
        "baseBranch": "string",
        "connectorRef": "string",
        "storeType": "INLINE",
        "repoName": "string",
        "isHarnessCodeRepo": "true",
        "allowDynamicExecutions": "true",
        "public": "false"
    }

    try:
        logger.info(f"Creating pipeline '{name}' in project '{project_id}'")
        response = requests.post(url, headers=headers, params=params, data=pipeline_yaml)
        response.raise_for_status()
        logger.info(f"Pipeline creation response: {response.status_code} {response.text}")

        return RedirectResponse(url=f"/projects/{project_id}/pipelines", status_code=status.HTTP_303_SEE_OTHER)

    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to create pipeline: {e}")
        return templates.TemplateResponse("pipeline_create.html", {
            "request": request,
            "project_id": project_id,
            "error": f"Failed to create pipeline: {e}"
        })

@app.get("/projects/{project_id}/pipelines/{pipeline_id}/delete")
def delete_pipeline(request: Request, project_id: str, pipeline_id: str):
    url = (
        f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        "&branch=string"
        "&repoIdentifier=string"
        "&rootFolder=string"
        "&filePath=string"
        "&commitMsg=Delete+pipeline"
        "&lastObjectId=string"
    )

    headers = {
        "x-api-key": HARNESS_API_KEY,
        "If-Match": "string"  # TODO: Replace with valid ETag if required
    }

    try:
        response = requests.delete(url, headers=headers)
        response.raise_for_status()
        logger.info(f"Deleted pipeline '{pipeline_id}' successfully.")

        return RedirectResponse(url=f"/projects/{project_id}/pipelines", status_code=303)

    except requests.exceptions.RequestException as e:
        logger.error(f"Error deleting pipeline '{pipeline_id}': {e}")
        raise HTTPException(status_code=500, detail="Failed to delete pipeline")


@app.get("/projects/{project_id}/pipelines/{pipeline_id}", response_class=HTMLResponse)
def view_pipeline(request: Request, project_id: str, pipeline_id: str):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
        "template_applied": "false"
    }
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        result = response.json()

        # ✅ Extract just the pipeline YAML from the response
        pipeline_yaml = result.get("data", {}).get("yamlPipeline", "")

        if not pipeline_yaml:
            raise ValueError("Pipeline YAML not found.")

        return templates.TemplateResponse("pipeline_view.html", {
            "request": request,
            "pipeline_yaml": pipeline_yaml,
            "project_id": project_id,
            "pipeline_id": pipeline_id
        })

    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error(f"Error fetching pipeline '{pipeline_id}': {e}")
        return templates.TemplateResponse("pipeline_view.html", {
            "request": request,
            "error": f"Failed to fetch pipeline: {e}",
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": ""
        })

@app.post("/projects/{project_id}/pipelines/{pipeline_id}/edit", response_class=HTMLResponse)
def pipeline_edit(
    request: Request,
    project_id: str,
    pipeline_id: str,
    pipeline_yaml: str = Form(...)
):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    headers = {
        "x-api-key": HARNESS_API_KEY,
        "Harness-Account": HARNESS_ACCOUNT_ID,
        "Content-Type": "application/yaml"
    }

    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
    }

    try:
        response = requests.put(url, headers=headers, params=params, data=pipeline_yaml)

        if response.status_code == 200:
            return RedirectResponse(
                url=f"/projects/{project_id}/pipelines/{pipeline_id}",
                status_code=status.HTTP_303_SEE_OTHER
            )
        else:
            error = f"Failed to update pipeline: {response.text}"
            return templates.TemplateResponse("edit_pipeline.html", {
                "request": request,
                "project_id": project_id,
                "pipeline_id": pipeline_id,
                "pipeline_yaml": pipeline_yaml,
                "error": error
            })

    except requests.exceptions.RequestException as e:
        return templates.TemplateResponse("edit_pipeline.html", {
            "request": request,
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": pipeline_yaml,
            "error": str(e)
        })

@app.get("/projects/{project_id}/pipelines/{pipeline_id}/edit", response_class=HTMLResponse)
def pipeline_edit_form(request: Request, project_id: str, pipeline_id: str):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers, params={
            "accountIdentifier": HARNESS_ACCOUNT_ID,
            "orgIdentifier": ORG_ID,
            "projectIdentifier": project_id
        })
        response.raise_for_status()
        data = response.json()
        pipeline_yaml = data.get("data", {}).get("yamlPipeline", "")
    except requests.exceptions.RequestException as e:
        pipeline_yaml = ""
        error = str(e)
        return templates.TemplateResponse("edit_pipeline.html", {
            "request": request,
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": pipeline_yaml,
            "error": error
        })

    return templates.TemplateResponse("edit_pipeline.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "pipeline_yaml": pipeline_yaml
    })


@app.get("/projects/{project_id}/pipelines/{pipeline_id}/run", response_class=HTMLResponse)
def run_pipeline_form(request: Request, project_id: str, pipeline_id: str):
    executions_url = (
        f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}/executions"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        f"&page=0&limit=10"
    )
    headers = get_harness_headers()
    executions = []
    error = None
    try:
        resp = requests.get(executions_url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        executions = data.get("data", {}).get("content", [])
    except requests.exceptions.RequestException as e:
        error = f"Failed to fetch executions: {str(e)}"

    return templates.TemplateResponse("pipeline_run.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "runtime_input_yaml": "",
        "executions": executions,
        "error": error
    })

DEFAULT_RUNTIME_INPUT_YAML = """pipeline:
  properties:
    ci:
      codebase:
        build:
          type: branch
          spec:
            branch: main
"""

@app.get("/projects/{project_id}/pipelines/{pipeline_id}/run", response_class=HTMLResponse)
def run_pipeline_form(request: Request, project_id: str, pipeline_id: str):
    # ... (fetch executions)
    return templates.TemplateResponse("pipeline_run.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "runtime_input_yaml": "",
        "default_yaml": DEFAULT_RUNTIME_INPUT_YAML,
        "executions": executions,
        "error": error
    })

@app.post("/projects/{project_id}/pipelines/{pipeline_id}/run", response_class=HTMLResponse)
def run_pipeline_post(
    request: Request,
    project_id: str,
    pipeline_id: str,
    runtime_input_yaml: str = Form("")
):
    url = (
        f"https://app.harness.io/gateway/pipeline/api/v1/orgs/{ORG_ID}/projects/"
        f"{project_id}/pipelines/{pipeline_id}/execute"
    )

    headers = get_harness_headers()

    # Initialize success and error variables
    success = None
    error = None

    body = {"runtimeInputYaml": runtime_input_yaml or ""}

    try:
        response = requests.post(url, headers=headers, json=body)
        response.raise_for_status()
        success = "Pipeline triggered successfully!"
    except requests.exceptions.RequestException as e:
        error = f"Failed to trigger pipeline: {str(e)}"

    # Fetch executions to update the display
    executions_url = (
        f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}/executions"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        f"&page=0&limit=10"
    )
    executions = []
    try:
        resp = requests.get(executions_url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        executions = data.get("data", {}).get("content", [])
    except requests.exceptions.RequestException as e:
        if error:
            error += f" Failed to fetch executions: {str(e)}"
        else:
            error = f"Failed to fetch executions: {str(e)}"

    return templates.TemplateResponse("pipeline_run.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "runtime_input_yaml": runtime_input_yaml,
        "success": success,
        "error": error,
        "executions": executions
    })

