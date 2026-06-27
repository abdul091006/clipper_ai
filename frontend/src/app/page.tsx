import Image from "next/image";
import Link from "next/link";
import {
  ArrowRight,
  BadgeCheck,
  Captions,
  Clapperboard,
  Gauge,
  LayoutDashboard,
  Scissors,
  Sparkles,
} from "lucide-react";

const stats = [
  { label: "Portrait render", value: "9:16" },
  { label: "Clip length", value: "18-60s" },
  { label: "Ranking", value: "Viral score" },
];

const workflow = [
  {
    icon: Clapperboard,
    title: "Paste YouTube URL",
    text: "Backend membuat job dan menyerahkan video ke AI service.",
  },
  {
    icon: Gauge,
    title: "Rank viral moments",
    text: "Transcript, hook, pacing, emotion, dan payoff dipakai untuk memilih momen terbaik.",
  },
  {
    icon: Captions,
    title: "Edited output",
    text: "Clip portrait dirender dengan subtitle, title hook, audio normalization, dan metadata upload.",
  },
];

const checks = [
  "Auth JWT siap untuk multi-user",
  "Dashboard job async",
  "AI service bisa diganti tanpa membongkar FE",
  "Docker Compose untuk semua service",
];

export default function LandingPage() {
  return (
    <main className="min-h-screen bg-paper text-ink">
      <header className="fixed left-0 right-0 top-0 z-30 border-b border-white/15 bg-ink/45 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
          <Link href="/" className="flex items-center gap-3 text-white">
            <span className="flex h-9 w-9 items-center justify-center rounded bg-coral">
              <Scissors size={19} strokeWidth={2.4} />
            </span>
            <span className="text-lg font-semibold">Clipper AI</span>
          </Link>
          <nav className="hidden items-center gap-7 text-sm font-medium text-white/82 md:flex">
            <a href="#workflow">Workflow</a>
            <a href="#stack">Stack</a>
            <Link href="/dashboard">Dashboard</Link>
          </nav>
          <Link
            href="/dashboard"
            className="inline-flex h-10 items-center gap-2 rounded bg-white px-4 text-sm font-semibold text-ink shadow-soft transition hover:bg-lime"
          >
            <LayoutDashboard size={17} />
            Buka app
          </Link>
        </div>
      </header>

      <section className="relative flex min-h-[92svh] items-center overflow-hidden pt-16">
        <Image
          src="/images/hero-clipper.png"
          alt="AI video clipping workflow"
          fill
          priority
          unoptimized
          className="object-cover"
        />
        <div className="absolute inset-0 bg-black/58" />
        <div className="relative z-10 mx-auto grid w-full max-w-7xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1.02fr_0.72fr] lg:items-end">
          <div className="max-w-3xl text-white">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-4 py-2 text-sm font-medium backdrop-blur">
              <Sparkles size={16} className="text-lime" />
              From long-form video to upload-ready shorts
            </div>
            <h1 className="max-w-4xl text-5xl font-semibold leading-[1.02] tracking-normal sm:text-6xl lg:text-7xl">
              Clipper AI
            </h1>
            <p className="mt-6 max-w-2xl text-lg leading-8 text-white/82 sm:text-xl">
              Masukkan link YouTube, biarkan AI memilih momen paling kuat, lalu
              hasilkan short portrait yang sudah punya subtitle, hook, dan skor
              upload.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <Link
                href="/dashboard"
                className="inline-flex h-12 items-center justify-center gap-2 rounded bg-coral px-6 text-sm font-bold text-white transition hover:bg-white hover:text-ink"
              >
                Mulai buat clip
                <ArrowRight size={18} />
              </Link>
              <a
                href="#workflow"
                className="inline-flex h-12 items-center justify-center gap-2 rounded border border-white/28 px-6 text-sm font-bold text-white transition hover:bg-white/12"
              >
                Lihat workflow
              </a>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-1">
            {stats.map((item) => (
              <div
                key={item.label}
                className="rounded border border-white/18 bg-white/11 p-4 text-white backdrop-blur"
              >
                <p className="text-sm text-white/70">{item.label}</p>
                <p className="mt-2 text-2xl font-semibold">{item.value}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="workflow" className="border-b border-line bg-white py-20">
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
            <div>
              <p className="text-sm font-bold uppercase tracking-[0.22em] text-coral">
                Workflow
              </p>
              <h2 className="mt-3 max-w-2xl text-3xl font-semibold tracking-normal sm:text-4xl">
                Satu pipeline dari URL sampai file short siap upload.
              </h2>
            </div>
            <Link
              href="/dashboard"
              className="inline-flex h-11 w-fit items-center gap-2 rounded bg-ink px-5 text-sm font-semibold text-white transition hover:bg-cyan"
            >
              <LayoutDashboard size={17} />
              Masuk dashboard
            </Link>
          </div>

          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {workflow.map((item) => (
              <article key={item.title} className="rounded border border-line bg-paper p-6">
                <item.icon className="text-cyan" size={28} />
                <h3 className="mt-5 text-xl font-semibold">{item.title}</h3>
                <p className="mt-3 leading-7 text-muted">{item.text}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="stack" className="bg-paper py-20">
        <div className="mx-auto grid max-w-7xl gap-10 px-5 sm:px-8 lg:grid-cols-[0.85fr_1fr]">
          <div>
            <p className="text-sm font-bold uppercase tracking-[0.22em] text-cyan">
              Product-ready base
            </p>
            <h2 className="mt-3 text-3xl font-semibold tracking-normal sm:text-4xl">
              Frontend, backend, dan AI dipisah jelas.
            </h2>
            <p className="mt-5 leading-8 text-muted">
              FE bicara ke Go API, Go API mengatur auth dan job, lalu AI service
              menjalankan pipeline clipping. Struktur ini enak dibesarkan untuk
              billing, queue, storage cloud, dan analytics.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {checks.map((item) => (
              <div
                key={item}
                className="flex min-h-24 items-start gap-3 rounded border border-line bg-white p-5"
              >
                <BadgeCheck className="mt-1 text-lime" size={22} />
                <p className="font-medium leading-7">{item}</p>
              </div>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
