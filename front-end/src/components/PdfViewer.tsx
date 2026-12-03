import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Stack,
  Typography,
} from "@mui/material";
import { Component, useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Document, Page, pdfjs } from "react-pdf";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/legacy/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

type PdfViewerProps = {
  onReady?: () => void;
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

function isIPad() {
  return (
    /iPad/i.test(window.navigator.userAgent) ||
    (window.navigator.platform === "MacIntel" &&
      window.navigator.maxTouchPoints > 1)
  );
}

type PdfErrorBoundaryProps = {
  children: ReactNode;
  onError?: () => void;
  url: string;
};

type PdfErrorBoundaryState = {
  hasError: boolean;
};

class PdfErrorBoundary extends Component<
  PdfErrorBoundaryProps,
  PdfErrorBoundaryState
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch() {
    this.props.onError?.();
  }

  componentDidUpdate(previousProps: PdfErrorBoundaryProps) {
    if (previousProps.url !== this.props.url && this.state.hasError) {
      this.setState({ hasError: false });
    }
  }

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <Alert severity="error" sx={{ width: "min(100%, 920px)" }}>
        <Stack spacing={1.5} alignItems="flex-start">
          <Typography>
            We couldn't display this PDF on this device. The rest of the page is
            still available.
          </Typography>
          <Button
            component="a"
            href={this.props.url}
            target="_blank"
            rel="noopener noreferrer"
            variant="outlined"
          >
            Open PDF in New Tab
          </Button>
        </Stack>
      </Alert>
    );
  }
}

function PdfViewerContent({ onReady, title, url }: PdfViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const renderedPagesRef = useRef(new Set<number>());
  const readyRef = useRef(false);
  const [containerWidth, setContainerWidth] = useState(0);
  const [renderedPageCount, setRenderedPageCount] = useState(0);
  const [loadedDocument, setLoadedDocument] = useState({
    pageCount: 0,
    url: "",
  });
  const [pageNumber, setPageNumber] = useState(1);
  const usePagedViewer = isIPad();
  const pageCount = loadedDocument.url === url ? loadedDocument.pageCount : 0;
  const renderPixelRatio = usePagedViewer
    ? Math.min(window.devicePixelRatio || 1, 1.5)
    : window.devicePixelRatio || 1;
  const visiblePageNumbers = usePagedViewer
    ? [pageNumber]
    : Array.from(
        { length: Math.min(renderedPageCount + 1, pageCount) },
        (_value, index) => index + 1,
      );

  const markReady = useCallback(() => {
    if (readyRef.current) {
      return;
    }

    readyRef.current = true;
    onReady?.();
  }, [onReady]);

  useEffect(() => {
    renderedPagesRef.current.clear();
    readyRef.current = false;
    setRenderedPageCount(0);
    setPageNumber(1);
  }, [url]);

  const handlePageSettled = useCallback(
    (renderedPageNumber: number) => {
      renderedPagesRef.current.add(renderedPageNumber);
      setRenderedPageCount(renderedPagesRef.current.size);
      if (usePagedViewer || renderedPageNumber === 1) {
        markReady();
      }
    },
    [markReady, usePagedViewer],
  );

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const updateWidth = () =>
      setContainerWidth(Math.floor(container.clientWidth));
    updateWidth();

    if (typeof window.ResizeObserver === "function") {
      const observer = new window.ResizeObserver(updateWidth);
      observer.observe(container);
      return () => observer.disconnect();
    }

    window.addEventListener("resize", updateWidth);
    return () => window.removeEventListener("resize", updateWidth);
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
        onLoadError={markReady}
        onLoadSuccess={({ numPages }) =>
          setLoadedDocument({ pageCount: numPages, url })
        }
      >
        {usePagedViewer && pageCount > 1 ? (
          <Stack
            direction="row"
            spacing={1.5}
            alignItems="center"
            justifyContent="center"
            sx={{ width: "100%" }}
          >
            <Button
              variant="outlined"
              disabled={pageNumber <= 1}
              onClick={() => setPageNumber((page) => Math.max(page - 1, 1))}
            >
              Previous
            </Button>
            <Typography aria-live="polite" color="text.secondary">
              Page {pageNumber} of {pageCount}
            </Typography>
            <Button
              variant="outlined"
              disabled={pageNumber >= pageCount}
              onClick={() =>
                setPageNumber((page) => Math.min(page + 1, pageCount))
              }
            >
              Next
            </Button>
          </Stack>
        ) : null}
        {containerWidth > 0 && pageCount > 0
          ? visiblePageNumbers.map((visiblePageNumber) => (
              <Page
                key={`${url}-${visiblePageNumber}`}
                pageNumber={visiblePageNumber}
                width={Math.max(
                  containerWidth - (containerWidth < 600 ? 16 : 32),
                  280,
                )}
                devicePixelRatio={renderPixelRatio}
                renderAnnotationLayer={false}
                renderTextLayer={false}
                loading={null}
                onRenderError={() => handlePageSettled(visiblePageNumber)}
                onRenderSuccess={() => handlePageSettled(visiblePageNumber)}
                error={
                  <Alert severity="error" sx={{ width: "100%", maxWidth: 520 }}>
                    We couldn't render this page of the PDF.
                  </Alert>
                }
              />
            ))
          : null}
      </Document>
    </Box>
  );
}

export default function PdfViewer(props: PdfViewerProps) {
  return (
    <PdfErrorBoundary url={props.url} onError={props.onReady}>
      <PdfViewerContent {...props} />
    </PdfErrorBoundary>
  );
}
