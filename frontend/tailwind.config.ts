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
        wa: {
          header: "#075E54",
          teal: "#008069",
          light: "#25D366",
          bubbleOut: "#D9FDD3",
          bg: "#EFEAE2",
          panel: "#F0F2F5",
        },
      },
    },
  },
  plugins: [],
};

export default config;
