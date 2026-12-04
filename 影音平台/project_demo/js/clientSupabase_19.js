const SUPABASE_URL = 'https://bimnltrjmqlgwefpmvee.supabase.co';
const SUPABASE_ANON_KEY =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImJpbW5sdHJqbXFsZ3dlZnBtdmVlIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTYzODU2MDgsImV4cCI6MjExMTk2MTYwOH0.qC0dCrd-jRmU8nSDyWdJ93eKrfpwUlg4XOFi6kcDv-A';

export const _supabase = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
