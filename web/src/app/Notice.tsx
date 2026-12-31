import type { ReactNode } from "react";
import { CopyButton } from "../shared/CopyButton";
import type { SourceError } from "../shared/types";

export function Command({ children }: { children: string }) {
  return (
    <span className="command">
      <code className="mono">{children}</code>
      <CopyButton text={children} label="Copy" className="link" />
    </span>
  );
}

export function Notice({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="notice">
      <h2 className="notice-title">{title}</h2>
      <div className="notice-body">{children}</div>
      {action}
    </div>
  );
}

export function LoadError({ error, retry }: { error: SourceError; retry: () => void }) {
  const action = <button type="button" className="btn btn-quiet" onClick={retry}>Try again</button>;
  if (error.code === "offline")
    return (
      <Notice title="The server isn't running." action={action}>
        <p>Start it from the project folder, then try again.</p>
        <Command>python api.py</Command>
      </Notice>
    );
  if (error.code === "database")
    return (
      <Notice title="The job database couldn't be opened." action={action}>
        <p>Check that the data folder can be written to and the disk isn't full. The terminal running the app shows the exact error.</p>
      </Notice>
    );
  return <Notice title="Something went wrong." action={action}><p>{error.message}</p></Notice>;
}
