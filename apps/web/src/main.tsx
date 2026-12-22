import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// Base design system first, then App (and its screen CSS) so screen-level
// rules can override shared primitives where needed.
import './styles.css';
import { App } from './App';

const container = document.getElementById('root');
if (container) {
  createRoot(container).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
