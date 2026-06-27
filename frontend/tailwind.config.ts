import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        ink: "#121417",
        muted: "#5f6673",
        paper: "#f6f7fb",
        line: "#d9dde6",
        cyan: "#10b8d4",
        coral: "#ff6b57",
        lime: "#9edc4a",
      },
      boxShadow: {
        soft: "0 18px 60px rgba(18, 20, 23, 0.12)",
      },
    },
  },
  plugins: [],
};

export default config;

