const REF = "main";
const GITHUB_API = "https://api.github.com";
const USER_AGENT = "zendure-thursday-dispatch";

const TARGETS = [
  {
    owner: "wenxuanguo-jpg",
    repo: "zendure-weekly-hub",
    workflow: "weekly-price.yml",
  },
  {
    owner: "wenxuanguo-jpg",
    repo: "zendure-opinion-weekly",
    workflow: "weekly-opinion.yml",
  },
  {
    owner: "wenxuanguo-jpg",
    repo: "cert-matrix",
    workflow: "weekly-update.yml",
  },
] as const;

type Target = (typeof TARGETS)[number];

type DispatchResult = {
  owner: string;
  repo: string;
  workflow: string;
  ok: boolean;
  status?: number;
  error?: string;
};

function redact(text: string, token: string): string {
  if (!token) {
    return text;
  }
  return text.split(token).join("[redacted]");
}

async function readErrorBody(response: Response, token: string): Promise<string> {
  try {
    const body = (await response.text()).trim();
    if (!body) {
      return `GitHub returned HTTP ${response.status}`;
    }
    return redact(body.slice(0, 500), token);
  } catch {
    return `GitHub returned HTTP ${response.status}`;
  }
}

async function dispatchWorkflow(token: string, target: Target): Promise<DispatchResult> {
  const url =
    `${GITHUB_API}/repos/${target.owner}/${target.repo}` +
    `/actions/workflows/${target.workflow}/dispatches`;

  try {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({ ref: REF }),
    });

    if (response.status === 204 || response.ok) {
      return { ...target, ok: true, status: response.status };
    }

    return {
      ...target,
      ok: false,
      status: response.status,
      error: await readErrorBody(response, token),
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return {
      ...target,
      ok: false,
      error: redact(message, token),
    };
  }
}

function logResult(result: DispatchResult): void {
  const payload = {
    message: result.ok ? "workflow_dispatch succeeded" : "workflow_dispatch failed",
    owner: result.owner,
    repo: result.repo,
    workflow: result.workflow,
    ref: REF,
    status: result.status ?? null,
    error: result.error ?? null,
  };

  if (result.ok) {
    console.log(JSON.stringify(payload));
    return;
  }

  console.error(JSON.stringify(payload));
}

async function dispatchAll(env: Env): Promise<DispatchResult[]> {
  const token = env.GITHUB_DISPATCH_TOKEN?.trim() ?? "";
  if (!token) {
    console.error(
      JSON.stringify({
        message: "missing Worker secret",
        secret: "GITHUB_DISPATCH_TOKEN",
      }),
    );
    throw new Error("GITHUB_DISPATCH_TOKEN is not configured");
  }

  const results: DispatchResult[] = [];
  for (const target of TARGETS) {
    const result = await dispatchWorkflow(token, target);
    logResult(result);
    results.push(result);
  }
  return results;
}

export default {
  async scheduled(controller, env, _ctx): Promise<void> {
    console.log(
      JSON.stringify({
        message: "thursday dispatch started",
        cron: controller.cron,
        scheduledTime: new Date(controller.scheduledTime).toISOString(),
      }),
    );

    const results = await dispatchAll(env);
    const failed = results.filter((result) => !result.ok);
    console.log(
      JSON.stringify({
        message: "thursday dispatch finished",
        attempted: results.length,
        succeeded: results.length - failed.length,
        failed: failed.length,
      }),
    );

    if (failed.length > 0) {
      throw new Error(`${failed.length} workflow_dispatch request(s) failed`);
    }
  },

  async fetch(): Promise<Response> {
    return Response.json({
      service: "thursday-dispatch",
      note: "This Worker dispatches the three Thursday GitHub workflows from its cron trigger only.",
    });
  },
} satisfies ExportedHandler<Env>;
