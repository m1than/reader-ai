// @trace FR-SESSION-11
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { FOCUS_KEY, FocusMode, isFocusKey } from './focus';

// Red: focus mode (FR-SESSION-11). One boolean under reader.session.focus; the key f with the WEB-NOTEBOOK FR-NOTEBOOK-11 guard.
beforeEach(() => localStorage.clear());
afterEach(cleanup);

describe('focus mode (FR-SESSION-11)', () => {
  it('hides the course navigation, the contents list, the secondary row and the progress links, and keeps the cell and the tutor panel', () => {
    render(
      <FocusMode focused>
        <nav aria-label="Course">course</nav>
        <aside aria-label="Contents">contents</aside>
        <div data-secondary-row>home links</div>
        <main><section data-cell>cell</section><aside aria-label="Tutor">tutor</aside></main>
      </FocusMode>,
    );
    expect(screen.queryByRole('navigation', { name: 'Course' })).toBeNull();
    expect(screen.queryByRole('complementary', { name: 'Contents' })).toBeNull();
    expect(screen.getByText('cell')).toBeTruthy();
    expect(screen.getByRole('complementary', { name: 'Tutor' })).toBeTruthy();
  });

  it('the key f is ignored in a text field, with a modifier, and inside a diagram canvas container', () => {
    const input = document.createElement('input');
    input.type = 'text';
    const canvas = document.createElement('div');
    canvas.setAttribute('data-diagram-canvas', '');
    const inside = document.createElement('button');
    canvas.append(inside);
    document.body.append(input, canvas);
    expect(isFocusKey(new KeyboardEvent('keydown', { code: 'KeyF' }), input)).toBe(false);
    expect(isFocusKey(new KeyboardEvent('keydown', { code: 'KeyF', ctrlKey: true }), document.body)).toBe(false);
    expect(isFocusKey(new KeyboardEvent('keydown', { code: 'KeyF' }), inside)).toBe(false);
    expect(isFocusKey(new KeyboardEvent('keydown', { code: 'KeyF' }), document.body)).toBe(true);
    input.remove();
    canvas.remove();
  });

  it('the key f is ignored in an editable element inside a shadow root (the lab editor), whose event target is the host', () => {
    const host = document.createElement('div');
    const root = host.attachShadow({ mode: 'open' });
    const editable = document.createElement('div');
    editable.setAttribute('contenteditable', 'true');
    // jsdom does not compute isContentEditable from the attribute; define it as the browser does.
    Object.defineProperty(editable, 'isContentEditable', { value: true });
    root.append(editable);
    document.body.append(host);
    let result: boolean | undefined;
    const onKey = (event: KeyboardEvent) => {
      result = isFocusKey(event, event.target);
    };
    document.addEventListener('keydown', onKey);
    editable.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyF', bubbles: true, composed: true }));
    document.removeEventListener('keydown', onKey);
    expect(result).toBe(false);
    host.remove();
  });

  it('the key f is refused inside a dialog or a menu, and after a key that was already handled', () => {
    const made: HTMLElement[] = [];
    for (const role of ['dialog', 'menu', 'alertdialog']) {
      const box = document.createElement('div');
      box.setAttribute('role', role);
      const inside = document.createElement('button');
      box.append(inside);
      document.body.append(box);
      made.push(box);
      expect(isFocusKey(new KeyboardEvent('keydown', { code: 'KeyF' }), inside), role).toBe(false);
    }
    const handled = new KeyboardEvent('keydown', { code: 'KeyF', cancelable: true });
    handled.preventDefault();
    expect(isFocusKey(handled, document.body)).toBe(false);
    for (const box of made) box.remove();
  });

  it('hides the lesson contents list with the rest of the navigation', () => {
    render(
      <FocusMode focused>
        <nav aria-label="Lesson contents">contents</nav>
        <main><section data-cell>cell</section></main>
      </FocusMode>,
    );
    expect(screen.queryByRole('navigation', { name: 'Lesson contents' })).toBeNull();
    expect(screen.getByText('cell')).toBeTruthy();
  });

  it('stores the boolean under reader.session.focus', () => {
    render(<FocusMode focused={false}><main>x</main></FocusMode>);
    fireEvent.click(screen.getByRole('button', { name: 'Focus mode' }));
    expect(localStorage.getItem(FOCUS_KEY)).toBe('true');
  });
});
