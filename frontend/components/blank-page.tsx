type BlankPageProps = {
  title: string
  description: string
}

export function BlankPage({ title, description }: BlankPageProps) {
  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">{title}</h1>
      </header>
      <div className="flex flex-1 items-center justify-center p-6">
        <div className="flex max-w-sm flex-col items-center gap-2 text-center">
          <div className="rounded-md border border-dashed border-border px-4 py-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Coming soon
          </div>
          <p className="text-pretty text-sm text-muted-foreground">
            {description}
          </p>
        </div>
      </div>
    </>
  )
}
