import { NextResponse } from "next/server";
import { storePdf } from "@/lib/run-submit";

export const runtime = "nodejs";
export const maxDuration = 60;

export async function POST(request: Request) {
  try {
    const form = await request.formData();
    const file = form.get("file");
    if (!(file instanceof File)) {
      return NextResponse.json({ error: "pdf_file_required" }, { status: 400 });
    }
    const uploaded = await storePdf(file);
    return NextResponse.json(uploaded, { status: 201 });
  } catch (error) {
    const code = error instanceof Error ? error.message : "upload_failed";
    const status = code === "pdf_too_large" ? 413 : 400;
    return NextResponse.json({ error: code }, { status });
  }
}
