/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#f3efe6",
        card: "#fffcf8",
        ink: "#1c1915",
        muted: "#6d655c",
        line: "#e3dbd0",
        pine: "#1f4b3a",
        moss: "#2f6d4f",
        rust: "#8d3b2a",
        amber: "#a15c12",
        rail: "#171512",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
