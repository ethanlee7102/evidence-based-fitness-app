export function AnalysisScreen() {
  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-3xl font-medium mb-2">Analysis</h1>
      <p className="text-fg-2 mb-8">AI-powered insights and trends from your training data.</p>

      <div className="bg-surface border border-line rounded-xl p-8 text-center">
        <div className="text-5xl mb-4">📊</div>
        <h2 className="text-xl font-semibold mb-2">Not Enough Data</h2>
        <p className="text-fg-2">
          Log more workouts to unlock AI-powered analysis and personalized insights.
        </p>
      </div>
    </div>
  )
}
