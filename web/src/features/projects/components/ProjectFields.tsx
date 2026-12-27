import { useState } from 'react';
import { useController, useFormContext, useWatch } from 'react-hook-form';
import { Field } from '../../../components/shared/form';
import en from '../../../i18n/en.json';
import type { FieldName, ProjectInput } from '../schema';
import { categories, visibilities } from '../types';

const t = en.projects;
const box = 'min-h-11 w-full rounded-lg border border-border bg-surface px-3 py-2';

function TagInput({ name }: { name: 'keywords' | 'technologies' }) {
  const { field: { ref: inputRef, value, onChange, onBlur }, fieldState } = useController<ProjectInput, typeof name>({ name });
  const [text, setText] = useState('');
  const tags = value ?? [];
  const add = () => {
    const tag = text.trim();
    if (tag && !tags.includes(tag)) onChange([...tags, tag]);
    setText('');
  };
  return (
    <div>
      <Field label={t[name]} hint={t.tagHint} error={fieldState.error?.message} ref={inputRef} value={text}
        onChange={(e) => setText(e.target.value)} onBlur={() => { add(); onBlur(); }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); }
          if (e.key === 'Backspace' && !text) onChange(tags.slice(0, -1));
        }} />
      <ul className="flex flex-wrap gap-2">
        {tags.map((tag) => (
          <li key={tag}><button type="button" aria-label={`${t.remove} ${tag}`} className="min-h-11 rounded-lg border border-border px-3"
            onClick={() => onChange(tags.filter((x) => x !== tag))}>{tag} ×</button></li>
        ))}
      </ul>
    </div>
  );
}

function Control({ name }: { name: FieldName }) {
  const { register, formState: { errors } } = useFormContext<ProjectInput>();
  const abstract = useWatch<ProjectInput, 'abstract'>({ name: 'abstract' }) ?? '';
  const error = errors[name]?.message;
  const described = error ? `${name}-error` : undefined;
  const invalid = Boolean(error);
  if (name === 'keywords' || name === 'technologies') return <TagInput name={name} />;
  if (name === 'title') return <Field label={t.title} error={error} {...register(name)} />;
  if (name === 'academic_year') return <Field label={t.academic_year} type="number" error={error} {...register(name, { valueAsNumber: true })} />;
  const message = error && <p id={described} className="text-sm text-danger">{error}</p>;
  if (name === 'visibility') {
    return (
      <fieldset aria-describedby={described}>
        <legend>{t.visibility}</legend>
        {visibilities.map((v) => (
          <label key={v} className="mt-2 flex min-h-11 items-center gap-3 rounded-lg border border-border bg-surface p-3 has-[:checked]:border-primary">
            <input type="radio" value={v} aria-invalid={invalid} {...register(name)} />{t.visibilities[v]}
          </label>
        ))}
        {message}
      </fieldset>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={name}>{t[name]}</label>
      {name === 'category' ? (
        <select id={name} aria-invalid={invalid} aria-describedby={described} className={box} {...register(name)}>
          <option value="">{t.choose}</option>
          {categories.map((c) => <option key={c} value={c}>{t.categories[c]}</option>)}
        </select>
      ) : <textarea id={name} aria-invalid={invalid} rows={4} aria-describedby={described} className={box} {...register(name)} />}
      {name === 'abstract' && <p className="text-sm text-muted">{abstract.length.toLocaleString('en')} / 5,000</p>}
      {message}
    </div>
  );
}

export function ProjectFields({ names }: { names: FieldName[] }) {
  return <>{names.map((name) => <Control key={name} name={name} />)}</>;
}
