import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

import { sameOrigin, SESSION_COOKIE } from "@/lib/identity";

type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST" | "PATCH";

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function validPath(path: string[]) {
  if (path[0] !== "workspaces" || !uuid.test(path[1] ?? "") || path[2] !== "notifications")
    return false;
  if (path.length === 3) return true;
  if (path.length === 4) return ["unread-count", "read-all"].includes(path[3]);
  return path.length === 5 && uuid.test(path[3]) && path[4] === "read";
}

function failure(detail: string, status: number) {
  return NextResponse.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

async function forward(request: NextRequest, context: Context, method: Method) {
  const { path } = await context.params;
  if (!validPath(path)) return failure("Invalid notification route", 400);
  if (method !== "GET" && !sameOrigin(request)) return failure("Forbidden origin", 403);
  const session = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!session) return failure("Not authenticated", 401);
  const base = process.env.NOTIFICATION_API_URL;
  if (!base) return failure("NOTIFICATION_API_URL is missing", 503);
  const suffix =
    method === "GET" && path.length === 3 ? `?${new URL(request.url).searchParams.toString()}` : "";
  try {
    const upstream = await fetch(`${base.replace(/\/$/, "")}/api/${path.join("/")}/${suffix}`, {
      method,
      headers: { Authorization: `Bearer ${session}`, Accept: "application/json" },
      cache: "no-store",
      redirect: "manual",
    });
    if (upstream.status === 204) return new NextResponse(null, { status: 204 });
    const contentType = upstream.headers.get("content-type");
    if (!contentType?.includes("application/json"))
      return failure("Invalid notification service response", 502);
    const response = new NextResponse(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
    if (upstream.status === 401) {
      response.cookies.delete(SESSION_COOKIE);
      response.cookies.delete("temora_active_workspace");
    }
    return response;
  } catch {
    return failure("Notification service unavailable", 503);
  }
}

export async function GET(request: NextRequest, context: Context) {
  return forward(request, context, "GET");
}

export async function POST(request: NextRequest, context: Context) {
  return forward(request, context, "POST");
}

export async function PATCH(request: NextRequest, context: Context) {
  return forward(request, context, "PATCH");
}
