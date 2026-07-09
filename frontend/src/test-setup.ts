import "@testing-library/jest-dom";

// Mirror index.html's <html lang="he" dir="rtl"> — jsdom does not load index.html.
document.documentElement.setAttribute("dir", "rtl");
document.documentElement.setAttribute("lang", "he");
