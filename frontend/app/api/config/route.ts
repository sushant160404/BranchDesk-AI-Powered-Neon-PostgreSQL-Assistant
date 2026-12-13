import { NextResponse } from "next/server";

/**
 * Public, non-secret frontend configuration. Neon and Gemini keys live only in the Python
 * backend (backend/.env) and are never available to the browser or to this route.
 */
export function GET() {
  return NextResponse.json({
    apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  });
}
