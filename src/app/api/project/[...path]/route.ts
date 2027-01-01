
import { NextRequest, NextResponse } from "next/server";

import { bffErrorResponse as errorResponse, clearSessionCookies } from "@/lib/bff-response";
import { readJsonRequestBody } from "@/lib/bff-request";
import { sameOrigin } from "@/lib/identity";
import { projectFetch } from "@/lib/project";
import { isUuid } from "@/lib/validation";

type Context = {
  params: Promise<{ path: string[] }>;
};

type Method = "GET" | "POST" | "PATCH" | "DELETE";

function validPath(parts: string[]): boolean {
  if (
    parts.length < 3 ||
    parts.length > 6 ||
    parts[0] !== "workspaces" ||
    parts[2] !== "projects" ||
    !isUuid(parts[1])
  ) {
    return false;
  }

  if (parts.length >= 4 && !isUuid(parts[3])) {
    return false;
  }

  if (parts.length === 5 && !["archive", "restore", "boards"].includes(parts[4])) {
    return false;
  }

  if (parts.length === 6 && (parts[4] !== "boards" || !isUuid(parts[5]))) return false;

  return true;
}

async function forward(
  request: NextRequest,
  context: Context,
  method: Method,
) {
  const { path } = await context.params;

  if (!validPath(path)) {
    return errorResponse("Invalid project path.", 400);
  }

  if (method !== "GET" && !sameOrigin(request)) {
    return errorResponse("Forbidden origin.", 403);
  }

  let body: string | undefined;

  if (method === "POST" || method === "PATCH") {
    const parsed = await readJsonRequestBody(request);
    if (!parsed.ok) {
      return errorResponse(`${parsed.detail}.`, parsed.status);
    }
    body = parsed.body;
  }

  try {
    const upstream = await projectFetch(
      path.join("/"),
      {
        method,
        body,
      },
    );

    if (upstream.status === 204) {
      return new NextResponse(null, { status: 204 });
    }

    const contentType = upstream.headers.get("content-type");

    if (!contentType?.includes("application/json")) {
      return errorResponse("Invalid project response.", 502);
    }

    const response = new NextResponse(
      await upstream.text(),
      {
        status: upstream.status,
        headers: {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
        },
      },
    );

    if (upstream.status === 401) {
      clearSessionCookies(response);
    }

    return response;
  } catch {
    return errorResponse(
      "Project service unavailable.",
      503,
    );
  }
}

export async function GET(
  request: NextRequest,
  context: Context,
) {
  return forward(request, context, "GET");
}

export async function POST(
  request: NextRequest,
  context: Context,
) {
  return forward(request, context, "POST");
}

export async function PATCH(
  request: NextRequest,
  context: Context,
) {
  return forward(request, context, "PATCH");
}

export async function DELETE(
  request: NextRequest,
  context: Context,
) {
  return forward(request, context, "DELETE");
}
