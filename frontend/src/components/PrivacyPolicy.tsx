export function PrivacyPolicy() {
  return (
    <main className="privacy-page">
      <div className="privacy-content">
        <a className="privacy-back" href="/">← Pukar Labs</a>
        <p className="privacy-eyebrow">Pukar Labs</p>
        <h1>Privacy Policy</h1>
        <p className="privacy-intro">
          This policy describes how the Pukar Labs chat application handles information.
          Please avoid sharing sensitive information in conversations.
        </p>

        <section>
          <h2>Sign-in and authentication</h2>
          <p>
            The chat application does not implement Google or GitHub OAuth, collect OAuth profile
            information, or store user accounts, passwords, OAuth tokens, or login sessions.
            An access service in front of the application may independently require sign-in and
            receive information from your identity provider. Consult that service and Google or
            GitHub for their data practices; this application cannot describe what they collect
            or retain.
          </p>
        </section>

        <section>
          <h2>Guest use and conversation history</h2>
          <p>
            The application has no built-in sign-in or private guest mode. Conversations created
            through the chat are saved on the server, including messages, titles, timestamps,
            status, and pin state. Starting a new chat, closing the browser, or leaving the site
            does not delete them.
          </p>
          <p>
            History is shared: anyone with access to the application API can read, change, or
            delete all conversations. Do not assume a conversation is private from other users
            or operators.
          </p>
        </section>

        <section>
          <h2>Storage and embeddings</h2>
          <p>
            Conversation history is stored in PostgreSQL. For longer conversations, the app may
            send message text to a configured Ollama embedding service and cache numerical
            embeddings in PostgreSQL with pgvector to find relevant older messages. Embeddings
            are derived from message content and should also be treated as sensitive.
            The browser stores appearance and model preferences in local storage.
          </p>
        </section>

        <section>
          <h2>Model providers and tools</h2>
          <p>
            When you send a message, the selected model receives your prompt and relevant context,
            which can include recent and retrieved messages, system instructions, tool definitions
            and results, and approved knowledge-base excerpts. Available models depend on the
            deployment and can include external providers such as Google Gemini or an Ollama
            server. External providers process the information under their own terms and policies;
            their retention and use are outside this application’s control.
          </p>
          <p>
            If enabled, tools may send model-generated requests to configured services and return
            results to the model. If you use voice input, microphone audio is streamed to the
            configured transcription service; the transcript is added to your draft.
          </p>
        </section>

        <section>
          <h2>GitHub Copilot and subscriptions</h2>
          <p>
            The chat application does not currently integrate with GitHub Copilot, connect a
            Copilot account, or use your Copilot subscription. Selecting a model in this app does
            not sign you in to Copilot. Any separate use of Copilot is governed by GitHub’s terms
            and privacy practices.
          </p>
        </section>

        <section>
          <h2>Retention and deletion</h2>
          <p>
            The application does not set an automatic expiration period for saved conversations.
            You can delete a conversation from its sidebar menu; this removes its messages and
            associated cached message embeddings from the application database. Copies may remain
            in backups, logs, or external services, which are not cleared by that action.
          </p>
          <p>
            To request deletion or ask a privacy question, contact Pukar Subedi at{' '}
            <a href="mailto:subedipukar@gmail.com">subedipukar@gmail.com</a>. Please do not include
            sensitive conversation content in your initial request. We cannot promise a specific
            deletion timeframe or removal from third-party systems.
          </p>
        </section>
      </div>
    </main>
  )
}
