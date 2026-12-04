const SUPABASE_URL = 'https://ajwfszshtiueizyqbqvn.supabase.co';
const SUPABASE_ANON_KEY =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFqd2ZzenNodGl1ZWl6eXFicXZuIiwicm9sZSI6ImFub24iLCJpYXQiOjE3MTQwNDExNDYsImV4cCI6MjAyOTYxNzE0Nn0.gmFh7ob7r8EQPWh-TMdIymEwt0qC1jc6bTS6DTnz9C8';

export const _supabase = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
