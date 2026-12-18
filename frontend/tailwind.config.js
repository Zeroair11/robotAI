/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#EEF2FF",
          100: "#E0E7FF",
          500: "#6366F1",
          600: "#4F46E5",
          700: "#4338CA",
        },
        warm: {
          50: "#FFFBEB",
          100: "#FEF3C7",
          500: "#F59E0B",
        },
      },
    },
  },
  plugins: [],
};
