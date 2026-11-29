import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

type PdfViewerProps = {
  title: string;
  url: string;
};

function LoadingMessage() {
  return (
    <Stack spacing={2} alignItems="center" sx={{ py: 10 }}>
      <CircularProgress size={34} sx={{ color: "#14532d" }} />
      <Typography color="text.secondary">Loading sheet music...</Typography>
    </Stack>
  );
}

export default function PdfViewer({ title, url }: PdfViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [containerWidth, setContainerWidth] = useState(0);
  const [pageCount, setPageCount] = useState(0);

  useEffect(() => {
    setPageCount(0);
  }, [url]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const updateWidth = () =>
      setContainerWidth(Math.floor(container.clientWidth));
    updateWidth();

    const observer = new ResizeObserver(updateWidth);
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  return (
    <Box
      ref={containerRef}
      aria-label={`${title} sheet music`}
      sx={{
        width: "min(100%, 920px)",
        minHeight: 360,
        borderRadius: 3,
        overflow: "hidden",
        border: "1px solid rgba(87, 83, 78, 0.14)",
        bgcolor: "#e7e5e4",
        "& .react-pdf__Document": {
          display: "flex",
          flexDirection: "column",
          gap: 2,
          alignItems: "center",
          p: { xs: 1, sm: 2 },
        },
        "& .react-pdf__Page": {
          maxWidth: "100%",
          boxShadow: "0 8px 24px rgba(28, 25, 23, 0.12)",
        },
        "& .react-pdf__Page canvas": {
          display: "block",
          maxWidth: "100%",
          height: "auto !important",
        },
      }}
    >
      <Document
        key={url}
        file={url}
        loading={<LoadingMessage />}
        error={
          <Alert severity="error" sx={{ width: "100%", maxWidth: 520, my: 8 }}>
            We couldn't display this PDF. Try opening it in a new tab.
          </Alert>
        }
        onLoadSuccess={({ numPages }) => setPageCount(numPages)}
      >
        {containerWidth > 0
          ? Array.from({ length: pageCount }, (_value, index) => (
              <Page
                key={`${url}-${index + 1}`}
                pageNumber={index + 1}
                width={Math.max(
                  containerWidth - (containerWidth < 600 ? 16 : 32),
                  280,
                )}
                renderAnnotationLayer={false}
                renderTextLayer={false}
              />
            ))
          : null}
      </Document>
    </Box>
  );
}
