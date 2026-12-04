"""Create a program that uses a NoSQL and an SQL database.
Add the attached CSV file as data to your databases so that
1/3 exists in the NoSQL database, 
1/3 exists in the SQL database and 
1/3 exists in both. 
Implement a front where 
a user can search for all data that exists in the databases and individually each database. 
Allow the user to modify the data and implement a replication protocol in your system."""

import pymongo
import psycopg
import csv
import json


#Database connections
postgres_db = psycopg.connect(host="localhost", port="5432", dbname="assingment_4", user="postgres", password="admin")
pg_cursor = postgres_db.cursor()

#mongodb
mongo_connection = pymongo.MongoClient("mongodb+srv://sasu89sp_db_user:admin@cluster0.o4utu4o.mongodb.net/")
mongo_db = mongo_connection["assingment_4"]
mongo_collection = mongo_db["transactions"]

def initialize_dbs():
    with open('Sales_transactions_2022_2025.csv', mode='r', newline='', encoding='utf-8') as csvfile:
        data = list(csv.DictReader(csvfile))
    with open ('output.json', mode='w', encoding='utf-8') as jsonfile:
        json.dump(data,jsonfile,indent=4)
    return



def main_menu():
    print("")
    print("1) search from pg")
    print("2) search from mongo")
    print("3) print all")
    print("0) Quit")
    return


def print_mongodb():
    result = mongo_collection.find({'Transaction_ID': 'T02016694'})
    for row in result:
        print(row)
    return

def print_pg():
    query = 'SELECT * FROM public.transactions WHERE "Transaction_ID" = \'T02011617\';'
    pg_cursor.execute(query)
    result = pg_cursor.fetchall()
    for row in result:
        print(row)
    return

def print_all():
    dump = [];
    
    
    query = 'SELECT * FROM public.transactions '
    pg_cursor.execute(query)
    result = pg_cursor.fetchall()
    for row in result:
        dump.append(row)

    result = mongo_collection.find({})
    for row in result:
        dump.append(row)

    selection = 99
    index = 0
    
    while selection != "0":
        print("Show 10 next? press 1 to continue, press 0 to exit")
        selection = input()
        
        if selection == "1":
            for row in dump[index:index + 10]:
                print(row)
            index += 10

        elif selection != "1" or "0":
            print("Indvalid input")
            
        elif selection == "0":            
            dump.clear()
            index = 0
            return

def update_pg():
    return


def update_mongo():
    return




def main():
    #initialize_dbs()
    menu_select = 99
    while (menu_select != "0"):
        main_menu()
        print("What would you like to do? ")
        menu_select = input()
        if menu_select == "1":
            print_pg()
        elif menu_select == "2":
            print_mongodb()
        elif menu_select == "3":
            print_all()
        elif menu_select == "0":
            return
        else:
            print ("Not a valid option.")
    
    
    return



main()
