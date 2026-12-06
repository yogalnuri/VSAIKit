'use client';

import { PlaygroundDiagram } from '@/components/playground-diagram';
import { record, text } from '@/application/playground';

function Code({ value }: { value: unknown }) {
  return <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-3 text-sm text-slate-100">{text(value)}</pre>;
}

export function PlaygroundOutput({ architect, developer, route, knowledge }: {
  architect: unknown; developer: unknown; route: unknown; knowledge: unknown;
}) {
  const design = record(architect);
  const code = record(developer);
  const tasks = Array.isArray(design?.tasks) ? design.tasks : [];
  const patches = Array.isArray(code?.file_patches) ? code.file_patches : [];
  return (
    <div className="space-y-6">
      {route != null && <section><h3 className="font-semibold">Clasificación</h3><Code value={JSON.stringify(route, null, 2)} /></section>}
      {knowledge != null && <section><h3 className="font-semibold">Conocimiento</h3><Code value={typeof knowledge === 'string' ? knowledge : JSON.stringify(knowledge, null, 2)} /></section>}
      {design && <section className="space-y-3">
        <h3 className="font-semibold">Diseño técnico</h3>
        <p className="whitespace-pre-wrap">{text(design.summary)}</p>
        {Array.isArray(design.affected_components) && <p>Componentes: {design.affected_components.filter((v): v is string => typeof v === 'string').join(', ')}</p>}
        {text(design.mermaid_diagram) && <PlaygroundDiagram source={text(design.mermaid_diagram)} />}
        <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <caption className="text-left font-semibold">Estimación horaria</caption>
          <thead><tr><th>Tarea</th><th>Mín. horas</th><th>Máx. horas</th><th>Riesgo</th></tr></thead>
          <tbody>{tasks.map((task, index) => {
            const row = record(task);
            return <tr key={index}><td>{text(row?.title)}</td><td>{String(row?.hours_min ?? '')}</td><td>{String(row?.hours_max ?? '')}</td><td>{text(row?.risk)}</td></tr>;
          })}</tbody>
        </table></div>
      </section>}
      {code && <section className="space-y-3">
        <h3 className="font-semibold">Código propuesto (solo lectura)</h3>
        <p className="whitespace-pre-wrap">{text(code.explanation)}</p>
        {patches.map((patch, index) => {
          const item = record(patch);
          const removed = text(item?.search_block);
          const added = text(item?.replace_block);
          return <div key={index} className="space-y-2 rounded border p-3">
            <h4 className="break-all font-medium">{text(item?.file_path)} {item?.is_new_file === true ? '(archivo nuevo)' : ''}</h4>
            <p>Diff propuesto</p>
            <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-3 text-sm">
              {removed && removed.split('\n').map((line, lineIndex) => <span className="block text-red-300" key={`removed-${lineIndex}`}>- {line}</span>)}
              {added && added.split('\n').map((line, lineIndex) => <span className="block text-green-300" key={`added-${lineIndex}`}>+ {line}</span>)}
            </pre>
          </div>;
        })}
        {text(code.unit_tests_code) && <><h4 className="font-medium">Tests propuestos</h4><Code value={code.unit_tests_code} /></>}
      </section>}
    </div>
  );
}
