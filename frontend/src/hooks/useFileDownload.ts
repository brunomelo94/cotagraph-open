import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchFile } from "@/api/client";
import {
  GENERATING_MESSAGE,
  IDLE,
  doneMessage,
  errorMessage,
  saveBlob,
  type DownloadState,
} from "@/lib/download";

/**
 * One file download with feedback: `start()` fetches the file, hands it to the browser and moves through
 * `loading` → `done` (with the row count the server reported) or `error` (a Portuguese message). A second
 * `start()` while one runs is ignored, so a double click never produces two files.
 */
export function useFileDownload(path: string, fallbackName: string) {
  const [state, setState] = useState<DownloadState>(IDLE);
  const running = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const start = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    setState({ status: "loading", message: GENERATING_MESSAGE });
    try {
      const file = await fetchFile(path);
      saveBlob(file.blob, file.filename ?? fallbackName);
      if (mounted.current) setState({ status: "done", message: doneMessage(file.rows) });
    } catch (error) {
      if (mounted.current) {
        setState({ status: "error", message: errorMessage(error instanceof ApiError ? error.status : null) });
      }
    } finally {
      running.current = false;
    }
  }, [path, fallbackName]);

  return { state, start };
}
