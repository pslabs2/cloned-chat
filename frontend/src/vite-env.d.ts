/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Commit the web build came from; set by the Dockerfile's GIT_SHA build arg. */
  readonly VITE_GIT_SHA?: string
}
