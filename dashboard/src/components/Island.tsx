import type { ComponentType } from "react";

/** A part of the page that becomes interactive: drawn at build time, with its properties beside it for the loader. */
export default function Island<P extends object>({ name, component: Component, props }: { name: string; component: ComponentType<P>; props: P }) {
  return (
    <>
      <div data-island={name}>
        <Component {...props} />
      </div>
      <script type="application/json" id={`props-${name}`} dangerouslySetInnerHTML={{ __html: JSON.stringify(props).replace(/</g, "\\u003c") }} />
    </>
  );
}
